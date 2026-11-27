# DW2 → DW1 Digimon port: Phase 1 notes

Status: Phase 1 (explore and report). Nothing under `games/` was modified, built or run.

Sources (shallow clones, 2026-10-10):

- `games/dw1` = [jype0/dw_decomp](https://github.com/jype0/dw_decomp) @ `83f99c5`, Digimon World (target)
- `games/dw2` = [Wyrelade/DW2-PC](https://github.com/Wyrelade/DW2-PC) @ `816ed0d`, Digimon World 2 (source)

Neither repo contains game data. Every asset described below comes from your own disc
images, and none has been dumped yet, so data-level claims are marked as such.

Legend:

- **[V] verified**: read directly in the decompiled C or its data tables (file:line given).
- **[I] inferred**: follows from the code, but not yet checked against real disc data.
- **[?] unknown**: needs a disc dump or an emulator test to settle.

Paths are relative to `dw12/`.

---

## 1. Project maps

### 1.1 DW1: `games/dw1` (jype0/dw_decomp)

- **What it is:** a matching decompilation of Digimon World (PS1) for 6 releases: us, eu, jp,
  jp_rev1, jp_trial, jp_bombom. Our target is **US, `SLUS_010.32`** (`mk/version/us.mk`).
- **Languages:** C for all game code. **[V]** `src/` has no `INCLUDE_ASM` left. The PsyQ
  libraries stay as asm that splat splits out of your disc (`config/us/main.yaml`).
- **Layout:**
  - `src/main/`: the main exe (models, animation, file I/O, partner, evolution, all stat tables)
  - `src/<overlay>/`: btl (battle), vs (VS mode), evl (evolution sequence), dooa (reincarnation),
    trn/trn2 (training), fish, kar (curling), mov, murd, endi, eab, dget, doo2, std, shop
  - `include/dw/*.h`: struct definitions
  - `config/<ver>/`: splat yaml, `symbols*.txt` (addresses and sizes), linker scripts
  - `text/<dir>/<file>.yaml`: in-game strings per language. `tools/gen_text.py` turns them into headers at build time.
  - `mk/`: make fragments (toolchain `mwcc` or `gcc`, platform `psx`)
- **Build (Linux only):** GNU make, `mipsel-linux-gnu` binutils/gcc, a Python venv
  (`requirements.txt`: splat64, spimdisasm…), `tools/dl_deps.sh` (downloads mwccwrap, metrowrap,
  mkpsxiso, objdiff, wibo), and Metrowerks CodeWarrior `cc_mips.dll` (proprietary, you would have
  to supply it). The Dockerfile and devcontainer wrap all of this. The steps are: init
  submodules → `dumpsxiso` your disc into `disks/us` → `make regenerate` → `make` → `make compare`.
  - `make TOOLCHAIN=gcc` builds a **non-matching** exe with modern GCC and needs no CodeWarrior.
    CI only checks that it compiles. **[?]** Nobody has shown that it boots.
- **Output:** `SLUS_010.32` plus overlay `*_REL.BIN` files. **[V]** There is no ISO rebuild
  target: mkpsxiso is downloaded, but only `dumpsxiso` is used.
- **Missing or broken in our clone:**
  - The submodules `external/{psyq_headers,m2c,decomp-permuter}` are empty (not initialized).
    `psyq_headers` is required to compile.
  - `asm/`, `disks/`, `bin/`, `build/` are gitignored. They come from your disc or from the downloads.
  - `cc_mips.dll` is not distributed. CI pulls it from a private repo.
  - The toolchain is Linux-only, so this Windows machine would need WSL2 or Docker.
  - None of this blocks a proof of concept that leaves the exe untouched (§6).

### 1.2 DW2: `games/dw2` (Wyrelade/DW2-PC)

- **What it is:** a PC port of Digimon World 2 (USA `SLUS-01193`), built on a complete matching
  decomp: all 1088 functions are matched C (`README.md`, `.recomp.json`). The tree holds both the
  byte-identical PS1 build and an SDL3 native build.
- **Languages:** the game code is C (PS1 side: GCC 2.8.1 / PsyQ). The PC layer is C as well:
  `psyq/` has PC versions of the PsyQ libraries, `backend/` emulates the GPU, SPU and MDEC, and
  `host/` holds the SDL3 window and pack code. Python for tools, a little C++ (imgui), GLSL
  shaders. The Rust code is vendored tooling in `tools/decomp-permuter`.
- **Layout:** `src/main` plus 7 overlays `src/stag0000..4000` (debug menu, title, card/VS party,
  city, battle, VS battle, dungeon), `include/`, `asm/USA` (PsyQ libs and remaining data),
  `configs/USA` (splat yaml, symbols, `pack_manifest.txt`, `include_bin*.txt`), `doc/`
  (`PACK_FORMAT.md`, `STATE_MAP.md`, `PSYQ_API.md`), `tools/`.
- **Build and run:**
  - PC: `python tools/build_native.py --arch x64 --release`. On Windows this needs WinLibs
    MinGW and the SDL3 dev package (`DW2_MINGW`, `DW2_SDL3`). It also needs your disc
    extracted to `dumps/disc/` (`dumpsxiso -pt`), because a few tables are `INCLUDE_BIN`'d
    from disc files.
  - PS1 matching build: `python3 tools/build_dw2.py`.
  - Running: `dw2.exe` builds `dw2.pak` from your raw 2352-byte image on first start.
- **Missing or caveats:**
  - `dumps/`, `assets/`, `build/` are absent, as expected.
  - The port checks every data file against SHA-256 hashes and has "no override folders or mod
    layers" (`doc/PACK_FORMAT.md`). It can't preview modified DW2 data. That doesn't matter
    here because we only read DW2.
  - The repo vendors Windows executables (`tools/windows/`: MIPS binutils, PSX gcc,
    `mkpsxiso.exe`/`dumpsxiso.exe`). **I did not run any of them.**
  - Doc inconsistency: `configs/USA/include_bin.txt` lists `cd_file_sectors` as `0x810` bytes,
    because the matching build stores only a prefix. The full table is `u16[0xE5B]` = `0x1CB6`
    bytes (`include_bin_native.txt`, `tools/dw2pack.py:30-32`). Use the full one.
  - `Rec18` (the animation pose record) has a header comment saying "size 0x20", but the
    struct is `0x18` bytes (`s16[3][3]` + `s16[3]`). The byte-matching build implies `0x18`.

---

## 2. DW1: how Digimon assets are stored and loaded

### 2.1 Disc file access [V]

- At runtime DW1 does **not** use ISO9660. It looks files up in `FILE_OFFSET_TABLE[819]` =
  `{sector, size, filename}`, which is compiled into the exe
  ([file_table_us.c:6](../games/dw1/src/main/file_table_us.c#L6)).
- `lookupFileTable` ([file.c:16](../games/dw1/src/main/file.c#L16)) strips the directory
  (`strrchr '\\'`) and returns the **first bare-filename match**. So directory names in paths
  are cosmetic.
- `readFile` ([file.c:80](../games/dw1/src/main/file.c#L80)) reads `ceil(size/2048)` sectors
  from the table's sector. `readFileSectors` ([file.c:134](../games/dw1/src/main/file.c#L134))
  reads N sectors starting at a sector offset.
- **Files are packed back to back.** Example: `AGUM.MMD` sits at sector `0xA0B` and is
  `0x1194C` bytes (36 sectors). The next file, `AIRD.MMD`, starts at `0xA0B + 36 = 0xA2F`.
  A replacement file must fit inside the old file's sector allocation, unless we rebuild the
  disc layout **and** the table in the exe.
- There are 178 `*.MMD` entries. The largest is `ETEM.MMD` at `0x17E14` bytes.

### 2.2 Digimon IDs and file names [V]

- `NUM_DIGIMON = 180` and `NUM_PARTNER_DIGIMON = 66`
  ([params.h:7-8](../games/dw1/include/dw/params.h#L7)).
- `PTR_DIGIMON_FILE_NAMES[180]` ([model.c:2503](../games/dw1/src/main/model.c#L2503)) maps an
  ID to a 4-letter stem: 0 = `BOYS` (the tamer), 1 = `BOTA`, 2 = `KORO`, **3 = `AGUM`
  (Agumon)**, and so on.

### 2.3 Model file (`.MMD`) [V]

`loadMMD(digiType, modelType)`, [model.c:3342](../games/dw1/src/main/model.c#L3342):

- **Path:** `"CHDAT\MMD" + ('0' + digiType/30) + "\" + name + ".MMD"`. The strings are at
  [model.c:448](../games/dw1/src/main/model.c#L448) and
  [model.c:2690](../games/dw1/src/main/model.c#L2690). The folder digit is patched in at
  [model.c:3395](../games/dw1/src/main/model.c#L3395).
- **Layout:** `u32 tmdOffset, u32 animTableOffset` (both relative to the file start), then the
  data ([model.c:3401-3402](../games/dw1/src/main/model.c#L3401)).
- **TMD part:** a standard Sony TMD (`TMDModel` in `include/dw/model.h`: id, flags, nobj, then
  objects), mapped with `GsMapModelingData`. **[I]** The flags must mean relative offsets
  (FIXP = 0), because libgs relocates them.
- There is one TMD object per bone that has a mesh: `GsLinkObject4(obj, objIndex)` in
  `initializeDigimonObject` ([model.c:2786](../games/dw1/src/main/model.c#L2786)).
- **Primitives:** `renderWireframed` ([model.c:3115](../games/dw1/src/main/model.c#L3115)) only
  knows lit, Gouraud, textured triangles (TMD mode `0x34–0x37`, `0x1C` bytes) and quads
  (`0x3C–0x3F`, `0x24` bytes).
- `updateTMDTextureData` ([graphics.c:156](../games/dw1/src/main/graphics.c#L156)) **stops at
  the first untextured primitive** (`(mode & 4) == 0`). Converted models must therefore be
  fully textured. For every primitive it:
  - adds `clutPage - 0x7A00` to CBA, so the CLUTs in the file are relative to `(0, 488)`;
  - replaces the TSB texture-page bits (low 5 bits) with the slot's page, keeping the file's
    colour-mode and blend bits;
  - adds `(offY << 8 | offX)` to every UV, so UVs in the file are relative to the Digimon's own
    texture region.
- **Model slots and buffers:**
  - Partner: `PARTNER_MODEL_BUFFER[0x18800]` (100,352 B,
    [main.c:3280](../games/dw1/src/main/main.c#L3280)). **This is a hard size cap for any
    partner MMD.**
  - Tamer: `TAMER_MODEL_BUFFER[0x7800]` ([main.c:3283](../games/dw1/src/main/main.c#L3283)).
  - NPCs: 5 slots, each `malloc3`'d to the file size
    ([model.c:3358-3406](../games/dw1/src/main/model.c#L3358)).
  - Evolution: `loadMMDAsync` ([model.c:3566](../games/dw1/src/main/model.c#L3566)) streams the
    TIM and MMD to the fixed address `0x80020000` ([evl.c:28](../games/dw1/src/evl/evl.c#L28),
    [dooa.c:32](../games/dw1/src/dooa/dooa.c#L32)). `applyMMD`
    ([model.c:3628](../games/dw1/src/main/model.c#L3628)) then `memcpy`s it into
    `PARTNER_MODEL_BUFFER`.
- `applyMMD` for NPCs also references split files, `CHDAT\TMDn\x.TMD` and `CHDAT\MTNn\x.MTN`
  ([model.c:2686-2688](../games/dw1/src/main/model.c#L2686)). **[I]** That path is probably dead:
  the US file table has no character TMD or MTN files (its 66 TMDs are map objects).

### 2.4 Skeleton [V]

- The skeleton is **not in the MMD**. It lives in the exe: `DIGIMON_SKELETONS[180]`
  ([model.c:2305](../games/dw1/src/main/model.c#L2305)) points at 77 shared `SkeletonBone`
  arrays. For example, Agumon (ID 3) uses `SKELETON_GABUMON[22]`
  ([model.c:474](../games/dw1/src/main/model.c#L474)).
- `SkeletonBone = { s8 objIndex (-1 = no mesh), s8 parentIndex (-1 = root) }`
  (`include/dw/model.h`).
- The bone count is `DIGIMON_DATA[type].boneCount`. Agumon has 22 bones, 16 of them with a mesh.
- **Partner cap: 34 bones**, from `PARTNER_POSITION_DATA[34]` and `PARTNER_MOMENTUM_DATA[34]`
  ([main.c:3278-3279](../games/dw1/src/main/main.c#L3278)). The tamer cap is 22.
- Bone 0 is the root and carries root motion. Type `0x71` is hardcoded to 1.5× scale
  ([model.c:2840](../games/dw1/src/main/model.c#L2840)).

### 2.5 Animation [V] (`src/main/anim.c`)

- **Animation table:** `u32` offsets relative to the table start, indexed by a `u8` animId.
  - An offset of 0 means the animation is missing. `startAnimation` then returns without doing
    anything ([anim.c:217](../games/dw1/src/main/anim.c#L217)).
  - Entry 0 is read **unconditionally** as the bind pose
    ([model.c:2837](../games/dw1/src/main/model.c#L2837)).
  - **[?]** The table length and the meaning of each animId (idle, walk, attack…) still need to
    be found.
- **Animation record** (`startAnimation`, [anim.c:201](../games/dw1/src/main/anim.c#L201)):
  - `s16` header: bit 15 = hasScale, bits 0–14 = frameCount.
  - For bones 1..N-1: `[s16 sx,sy,sz if hasScale] s16 rx,ry,rz` (4096 = 360°) `, s16 tx,ty,tz`.
    This is the starting pose. Bone 0 is skipped.
  - Then a stream of `s16` instruction words: bits 0–11 = trigger frame, bits 12–15 = opcode
    (`tickAnimation`, [anim.c:276](../games/dw1/src/main/anim.c#L276)).

| Opcode | Meaning |
|---|---|
| `0x0` | Keyframe. Followed by bone records while `word & 0x8000`: bits 0–5 = bone, bits 14–6 = mask over 9 channels (scale xyz, rot xyz, loc xyz). The next word is the duration in frames, then one `s16` **total delta** per channel in the mask. The engine spreads delta/duration over the frames and spreads the remainder out evenly ([anim.c:359](../games/dw1/src/main/anim.c#L359), [:398](../games/dw1/src/main/anim.c#L398), [:420](../games/dw1/src/main/anim.c#L420)). |
| `0x1` | Loop start. The low 8 bits are the count (`0xFF` = forever). |
| `0x2` | Loop end. The next word is the frame to jump back to. |
| `0x3` | `MoveImage` within the Digimon's own texture (eye and mouth frames). |
| `0x4` | Play a sound: (bank, id). Bank 4 = this Digimon's own voice bank. |

- The root bone's location channels move the entity through the world (`applyRootMomentum`,
  [anim.c:434](../games/dw1/src/main/anim.c#L434)).
- Rotations are Euler angles, turned into a matrix by PsyQ `RotMatrix`
  ([anim.c:119](../games/dw1/src/main/anim.c#L119)). **[?]** The exact axis order has to be
  confirmed numerically before converting anything.
- Animations are **delta-based**: they store changes, not absolute keys.
- `animateEntityTexture` ([anim.c:76](../games/dw1/src/main/anim.c#L76)) cycles texture frames
  for 9 hardcoded types (`0x09, 0x85, 0x68, 0x15, 0x6A, 0x8F, 0x65, 0x45, 0x7F`).
- **[?]** The game's animation tick rate (frames per second) is not established.

### 2.6 Texture [V code / I data]

- **[V]** All Digimon textures live in **one file, `ALLTIM.TIM`**: sector `0x3B6`, `0x32A000`
  bytes = **180 × `0x4800`**. Type *t* uses sectors `t*9 .. t*9+8`
  (`loadDigimonTexture`, [model.c:3271](../games/dw1/src/main/model.c#L3271)).
- **[V]** Each slot is a standard TIM read with `GsGetTimInfo(buf + 1)`, padded to 18,432 bytes.
- **[V]** Upload (`uploadModelTexture`, [model.c:3543](../games/dw1/src/main/model.c#L3543)): the
  pixels go to the slot's page at `(offX, offY)` and the CLUT to `((clutPage & 0x3F) * 16, clutPage >> 6)`.
- **[V]** VRAM placement:

| Who | tpage | Y offset | CLUT (x, y) | Pixels at VRAM |
|---|---|---|---|---|
| Tamer | `0x15` | 0 | (0, 488) | (320, 256) |
| Partner | `0x15` | `0x80` | (16, 488) | **(320, 384)** |
| NPC *k* (0–4) | `0x16 + k/2` | `(k%2) * 128` | ((k+2)*16, 488) | … |

- **[I] What follows from this layout:**
  - Each texture region is 64 VRAM halfwords × 128 lines, and the CLUT columns are 16 entries
    wide. So the textures are **4bpp: 256 × 128 pixels, 16 colours per palette.**
  - `renderFlatDigimon` ([model.c:2722](../games/dw1/src/main/model.c#L2722)) uses CLUT row +15
    (`+0x3C0`) and 15×15 sprites at u = `0xE0`/`0xF0`, v = `0x60`/`0x70`. So each TIM probably
    holds up to **16 palette rows** (y = 488–503), and the bottom-right 32×32 pixels hold the
    "flattened" sprites.
  - Budget check: 16,384 B of pixels + 512 B of CLUT + headers = 16,928 B, which fits in
    `0x4800`. To confirm, dump one slot header (`pmode, pw, ph, cw, ch`).

### 2.7 Stats, techs, evolution and text [V]

These are all compiled into the exe as C initializers, so the real values are in the repo.

| Table | Defined at | Record | Contents |
|---|---|---|---|
| `DIGIMON_DATA[180]` | [main.c:243](../games/dw1/src/main/main.c#L243) | `DigimonPara`, `0x34` B ([params.h:18](../games/dw1/include/dw/params.h#L18)) | `name[20]` (not in EU), boneCount, radius, height, type, level, special[3], drop item and chance, `moves[16]` |
| `MOVE_DATA[122]` | [item.c:123](../games/dw1/src/main/item.c#L123) | `Move` (`include/dw/move.h`) | distance, power, MP, iframes, range, special, status, accuracy… |
| `MOVE_NAMES` | symbol `0x80126054` (US) | `char *[]` | strings `STR_MOVE_NAME_*` (`config/us/symbols.txt`) |
| `EVOLUTION_REQS[63]` | [evolution.c:30](../games/dw1/src/main/evolution.c#L30) | `EvoRequirements` (`include/dw/evl.h`) | stat, care, weight, discipline, happiness, battles and techs gates |
| `EVOLUTION_STATS_GAINS[66]` | [evolution.c:348](../games/dw1/src/main/evolution.c#L348) | `EvoStatsGains` | stat bonus on evolving |
| `EVOLUTION_PATHS[62]` | [evolution.c:417](../games/dw1/src/main/evolution.c#L417) | `EvolutionPath {from[5], to[6]}` | branches, used at [evolution.c:701](../games/dw1/src/main/evolution.c#L701) |
| `RAISE_DATA[66]` | [partner_impl.c:40](../games/dw1/src/main/partner_impl.c#L40) | `RaiseData` (`include/dw/partner.h`) | hunger, sleep, poop, favourite food, training type, camera |
| Strings | `text/<dir>/<file>.yaml` | via `tools/gen_text.py` | per language. US is plain text, EU is full-width |

**[I]** The partner-only tables (66 entries) are indexed in partner-ID space, unlike the
180-entry tables. This needs checking before adding a species.

---

## 3. DW2: how Digimon assets are stored and loaded

### 3.1 Disc file access [V]

- Game data sits outside the ISO9660 tree. Files are **numeric IDs `0..0xE5A`**:
  - `Cd_FileLba s32[0xE5B]` at file offset `0x33F94` of `SLUS_011.93`;
  - `Cd_FileSectors u16[0xE5B]` at file offset `0x37900` (`doc/PACK_FORMAT.md`,
    `tools/dw2pack.py:30-32`).
- The tables give sector counts only, not byte sizes.
- Many files are containers: `Cd_GetFileEntry(id << 16 | n)`
  ([cd.c:56](../games/dw2/src/main/cd.c#L56)) returns `base + ((u32*)base)[n]`, so each one
  starts with a `u32` offset table.
- Loaded files go into a 0x50-entry cache. The heap spans `0x80075000–0x801FF000`
  (`doc/STATE_MAP.md`, "Memory map").

### 3.2 Per-Digimon index ("MODELDTx") [V]

- `Digi_FindDataById` ([digidata.c:40](../games/dw2/src/main/digidata.c#L40)) picks the file by
  ID range: `0xCB9` for IDs below `0x12C`, `0xCBB` for `0x190–0x1F4`, `0xCBA` otherwise
  ([digidata.c:30](../games/dw2/src/main/digidata.c#L30)). Sub-entry 0 is a zero-terminated
  array of `DigiData`.
- `DigiData` is `0x28` B ([156C.h:474](../games/dw2/include/main/156C.h#L474)): `nameOffset`;
  `packedId` (bit 0 = flag, bits 1–15 = Digimon ID, high half = **model file ID**);
  `animFiles[11]` (file IDs); `field_1E` (meaning not established); `hitFxOffsetY`;
  `castFxRow0-2`.

### 3.3 Model file [V layout; ? for a few fields]

`Gfx_AttachModel`, [dw2 model.c:36](../games/dw2/src/main/model.c#L36):

```
u32 timOffset          // sub-entry 0 = embedded TIM (texture)
u32 relocated          // 0 on disc, set to 1 at runtime
u32 boneCount
u32 vertOfs[boneCount]
u32 normOfs[boneCount]
u32 polyOfs[boneCount]
s32 depth[boneCount]
... texture-animation parts (GfxTexAnimPart, 156C.h:3044)
```

- **Vertex block (one per bone):** a 6-byte header whose first `s16` is the count, then
  `count × {s16 x, y, z}`, packed at 6 bytes each with no padding
  ([model.c:651](../games/dw2/src/main/model.c#L651)). Normal blocks have the same layout
  ([model.c:472](../games/dw2/src/main/model.c#L472)). Indices are `u8`, so a bone has at most
  256 vertices and 256 normals.
- **Polygon block (one per bone):** 4 sections, each `{s32 n; records}`
  ([model.c:196](../games/dw2/src/main/model.c#L196)):
  - quads A and quads B: `ModelQuadGT4`, `0x14` B: `u8 v[4], u8 normal[4], 4×(u,v), u16 clut, u16 tpage`;
  - tris A and tris B: `GfxModelTriGT3`, `0x10` B.
  - Section A is drawn semi-transparent (GPU code `0x3E`/`0x36`), section B opaque
    (`0x3C`/`0x34`) ([model.c:574](../games/dw2/src/main/model.c#L574)).
- **Hierarchy:** each bone has a depth (0–7) and bones are stored depth-first. A bone's parent is
  the most recent bone one level up (scratchpad stack in `Gfx_CalcModelBoneMatrices`,
  [model.c:104](../games/dw2/src/main/model.c#L104)). Nesting is at most 8 deep.
- **No bind pose:** `Gfx_ResetModelBones` ([anim.c:167](../games/dw2/src/main/anim.c#L167)) sets
  every bone to identity, and placement comes only from animation poses. Vertices are in
  bone-local space.

### 3.4 Animation [V]

`Anim_StepModelAnim`, [dw2 anim.c:98](../games/dw2/src/main/anim.c#L98):

- Each Digimon has up to 11 animation files (`DigiData.animFiles`) with 10 animations each.
  Animation *n* lives in file *n/10* at index *n%10* (`Anim_SetModelAnim`,
  [anim.c:38](../games/dw2/src/main/anim.c#L38)).
- **File layout:** a `u32` relocated flag, then `u32 poseTableOfs[boneCount]`, then the
  animation table: `u32` offsets (0 = missing) ending with the value 1.
- **Pose table (one per bone):** an array of `Rec18` = `{s16 m[3][3]` (rotation matrix,
  4096 = 1.0) `, s16 t[3]}`, `0x18` B each ([156C.h:212](../games/dw2/include/main/156C.h#L212)).
- **Animation stream:** for each frame, `boneCount` × `u8` pose indices (one per bone). After
  that comes an optional control byte: `0xFF` = end and hold; `0xFE` + `u16 LE` = loop to that
  stream position.
- The stream advances once every 2 ticks of `frameDelta`, i.e. **30 Hz**. Each bone can have
  at most 256 poses per file.
- In short, DW2 animation is **baked full matrices sampled every frame from a shared pose
  palette.** There are no Euler angles, no interpolation and no scale.

### 3.5 Texture [V code / I and ? data]

- The texture is a TIM embedded in the model file (sub-entry 0). `Gfx_GetTimPixelMode` reads
  the TIM flags `& 7` ([texslot.c](../games/dw2/src/main/texslot.c)).
- There are 64 VRAM texture slots (`Gfx_InitTexSlots`,
  [texslot.c:24](../games/dw2/src/main/texslot.c#L24)). Slot *i* sits at x = `0x3E0 - (i/2)*32`,
  y = `(i&1) * 256`, so each slot is 32 halfwords × 256 lines:
  - **4bpp: 128 × 256 px**
  - **8bpp: 64 × 256 px**, using only the first 32 slots
- Two slots share one tpage. A `uOffset` of 0 or 128 (4bpp) or 0 or 64 (8bpp) is added to U at
  draw time ([texslot.c:80](../games/dw2/src/main/texslot.c#L80)).
- **CLUT:** `Gfx_LoadTexSlotImage` ([texslot.c:50](../games/dw2/src/main/texslot.c#L50))
  uploads a 256-entry CLUT row to `(0, 0x1E0 + slot)` **only for 8bpp**. For 4bpp it skips the
  TIM's CLUT block entirely.
- The primitive's CLUT is computed as `t->clut + ((slot.vramY + clutRow) << 6 | slot.vramX >> 4)`.
  - **[I]** So 4bpp palettes are probably stored in the image pixels themselves (the slot's top
    rows).
  - **[?]** The 8bpp CLUT address doesn't obviously fit that formula. A data dump will settle it.
- **Eye blink and texture animation:** `GfxTexAnimPart` `DR_MOVE` copies inside the slot, on a
  random blink timer (`Gfx_AnimateModelTex`, [anim.c:243](../games/dw2/src/main/anim.c#L243)).

### 3.6 Stats, skills, evolution and text [V]

These all live in **disc data files**, not in the exe.

| Data | File ID | Accessor | Record |
|---|---|---|---|
| Species base ("DIGIMNDT") | `0xC6C` | `Digi_FindBaseData` [digibase.c:16](../games/dw2/src/main/digibase.c#L16) | `DigiBaseData`, `0x12` B ([156C.h:402](../games/dw2/include/main/156C.h#L402)): id, learnedSkill, dnaGroup, type/rank/specialty/growth nibbles, digivolve DP ranges `rangeBounds[5]` / `rangeValues[4]` |
| Digivolution | (in `0xC6C`) | `Digi_GetEvolutionTarget` [gamedata.c:30](../games/dw2/src/main/gamedata.c#L30) | maps a DP value to a target ID via those ranges. DNA results are in stag2000 `Stg20_DnaResultTbl`. |
| Enemy and starting sets | `0xC6F` | `Enemy_FindSetById` [gamedata.c:48](../games/dw2/src/main/gamedata.c#L48), `Digi_InitFromTable` [:84](../games/dw2/src/main/gamedata.c#L84) | `DigiInitRow`, `0x1E` B: hp, mp, level, attack, defense, speed, skill0–2 |
| Skills | `0x25B` | `Skill_FindById` [skill.c:46](../games/dw2/src/main/skill.c#L46) | `EntED40`, `0x44` B ([156C.h:508](../games/dw2/include/main/156C.h#L508)): MP, power, XA voice, status flags, name/desc offsets, effect files |
| Items | `0x45E` | `Item_FindById` [gamedata.c:177](../games/dw2/src/main/gamedata.c#L177) | |
| Species names | `nameOffset` into `0xCB9–0xCBB` | `Digi_GetDefaultName` [digidata.c:65](../games/dw2/src/main/digidata.c#L65) | up to 14 bytes |
| Text scripts | `0x1FD + n` | [text.c:855](../games/dw2/src/main/text.c#L855) | **[?]** custom encoding with a word dictionary (`Text_Word_*`) |

---

## 4. Comparison: what blocks moving a DW2 Digimon into DW1

| Aspect | DW1 (target) | DW2 (source) | Blocks the move? |
|---|---|---|---|
| Mesh container | Sony TMD inside the MMD | custom per-bone verts/normals/polys | **No.** Both store bone-local GT3/GT4 with per-vertex normals, so an offline converter can handle it. |
| Primitive types | lit textured GT3/GT4 only, and everything must be textured | textured GT3/GT4, split into semi-transparent and opaque sections | **Minor.** Map section A to the TMD ABE flag and TSB blend bits. **[?]** The look needs an emulator test. |
| Skeleton | in the **exe** (`DIGIMON_SKELETONS`, `boneCount`); explicit parent index; bones can have no mesh | in the **model file** (depth list); every bone has a mesh block | **Yes, for a true port.** Either patch the exe (new skeleton array and boneCount, ≤ 34 bones) or re-rig the DW2 mesh onto an existing DW1 skeleton. |
| Bind pose | the start values of animation 0 | none; it comes from animation poses | We must pick one DW2 animation frame as the reference pose. |
| Animation | Euler-angle delta bytecode, per-channel durations, optional scale, sound and texture opcodes | per-frame `u8` index into a palette of baked matrices, 30 Hz | **Yes, the biggest one.** Needs matrix → Euler conversion in exactly `RotMatrix`'s axis order **[?]**, then re-encoding as deltas. The animation IDs also mean different things (DW1 field/battle IDs vs DW2's 0–109 slots). |
| Texture size | 256×128 4bpp in a fixed `0x4800` slot | 128×256 4bpp, or 64×256 8bpp | **Workable for 4bpp:** same pixel count, so put the two 128×128 halves side by side and remap V ≥ 128. Polygons that cross v = 128 have to be split. 8bpp sources must be reduced to 16 colours per palette, which loses quality. |
| Palettes | 16 colours × up to 16 rows in a per-model column (y = 488–503) **[I]** | 4bpp: in the image **[I]**; 8bpp: 256 entries | Re-palettize. Row 15 is used by the flat sprite. |
| Texture conventions | flat-sprite area at (224–255, 96–127); `0x3` `MoveImage` ops; per-type texture cycling | random-timer blink via `GfxTexAnimPart` | Strip or ignore the texture ops at first. |
| File addressing | `FILE_OFFSET_TABLE` in the exe; matched by filename; files packed sector to sector | numeric ID tables in the exe | Replacing a file in place, within its sector allocation, needs **no exe edits**. |
| Size and memory | partner MMD ≤ `0x18800` B; disc slot for `AGUM.MMD` = 36 sectors (73,728 B); ≤ 34 bones; GPU packet buffer `GS_WORK_BASES[2][0x14000]` ([main.c:3275](../games/dw1/src/main/main.c#L3275)) | heap-allocated, no fixed cap | **[?]** DW2 polygon counts against DW1's budget. Measure this first. |
| Stats, techs, evolution | C tables in the exe | data files | Not a format blocker, but a new species means exe edits plus design work. |

---

## 5. Confidence summary

**Verified in code:**

- The MMD layout.
- The `FILE_OFFSET_TABLE` lookup and back-to-back packing.
- The `ALLTIM.TIM` slot scheme.
- The partner buffer, bone caps and VRAM placement.
- The DW1 animation bytecode.
- The DW2 model, animation and texture-slot layouts and the DW2 table file IDs.
- The locations of all the stat, move and evolution tables.

**Inferred, not yet checked against data:**

- DW1 textures are 4bpp 256×128 with up to 16 palette rows.
- TMD CBAs in the files are relative to `0x7A00`.
- The DW1 TMD/MTN split-file path is dead.
- DW2 4bpp palettes are stored inside the image.
- The partner-ID indexing of the 66-entry tables.

**Unknown:**

- `RotMatrix` axis order and the DW1 animation frame rate.
- What each animId means in either game.
- DW2 8bpp CLUT addressing.
- Real polygon and vertex counts of DW2 models compared with DW1.
- Whether `TOOLCHAIN=gcc` produces a DW1 exe that boots.
- The text encodings.

## 6. What this means for Phase 2 (not a plan yet)

- The lowest-risk first step needs **no exe changes**. Replace one existing DW1 Digimon's
  `.MMD` and `ALLTIM.TIM` slot in place, keep the files within their sector allocation and the
  `0x18800` partner buffer, and leave DW1's skeleton and animation table alone.
- Porting DW2's skeleton or animations is a later step that needs the exe build (or binary
  patching) and the matrix → Euler work.
- Before any of that, the tools must round-trip one unmodified DW1 Digimon byte for byte, so
  every later difference is ours.

## 7. Environment setup (in progress)

- `dw12/` is its own git repo (branch `main`, nothing committed yet), separate from `projekt/`.
- **Build host:** WSL2 Ubuntu 22.04 (user `faraz`), building in `work/dw1` on `/mnt/c`. That's
  slower than WSL's own filesystem, but it keeps all work under `./work/`.
- **`work/dw1`:** a WSL-side clone of `games/dw1` @ `83f99c5` with LF line endings (Windows git
  had checked `games/dw1` out with CRLF, which breaks its shell scripts) and submodules
  initialized. It is gitignored in `dw12`.
- **CodeWarrior:** `CodeWarrior for PlayStation Release 4.7z` contains one raw 2352-byte Mode 1
  hybrid image. `work/tools/raw2iso.py` converted it to a 2048-byte ISO under
  `work/vendor/codewarrior_r4/`, and `cc_mips.dll` was copied to `work/dw1/bin/cc_mips/cc_mips_40.dll`.
  - Version: "MIPS Compiler for PlayStation" 2.44.14.0, 1998-04-15, SHA-256
    `566f256b84caa06db953f25a82c09132b395d728bf05aa702d56abdb915de0ac`.
  - The repo publishes no reference hash, so `make compare` is the test of whether this is the
    right build.
- **apt:** installed on Ubuntu 22.04 after repairing a half-done Kerberos library upgrade
  (`dpkg --configure -a`, `apt --fix-broken install`).
- **Done in `work/dw1`:** `.venv` + `pip install -r requirements.txt`
  (`work/tools/wsl_setup_dw1_deps.sh`), and all 6 `tools/dl_deps.sh` downloads (SHA-256 OK).
- **22.04 was a dead end:** `bin/metrowrap/mw` needs glibc 2.39, and `mkpsxiso`/`dumpsxiso`
  need glibc 2.38, but 22.04 has 2.35. The upstream Dockerfile uses `ubuntu:noble` (24.04).
- **Now:** a separate WSL distro **`Ubuntu-24.04`** (24.04.5, glibc 2.39, user `bouncy`).
  Always run the tools with `wsl -d Ubuntu-24.04 -- bash work/tools/<script>.sh`. The old
  `Ubuntu` 22.04 distro is not used.
  - Its very first start mounted `C:` as `uid=0`, so `chmod` failed (venv, `dl_deps.sh`).
    `wsl --terminate Ubuntu-24.04` fixed it; the mount is now `uid=1000`.
  - **Toolchain verified:** `wsl_make_dw1.sh build/us/psx/mwcc/src/main/anim.c.o` compiles
    with CodeWarrior through metrowrap, wibo and mwccwrap, and the object has all 11 `anim.c`
    functions. `dumpsxiso`, `objdiff` and `wibo` run.
- **Disc:** `Digimon World (USA).bin/.cue` in the `dw12/` root (gitignored). A single
  `MODE2/2352` track, 162,318 sectors.
  - SHA-1 of the `.bin`: `5611645da66183e30d11fb6c11a2784ff47e1fdb`.
  - SHA-1 of `SLUS_010.32`: `31ec666b987d5b007dec40eecc4092d27ed9085b`.
- **Matching build: done.**
  - `wsl_dump_dw1.sh` extracted 820 files (336 MB) into `work/dw1/disks/us` plus `us.xml`
    (the mkpsxiso rebuild layout).
  - `wsl_make_dw1.sh regenerate` took 27 s and `wsl_make_dw1.sh` (the build) took 30 s.
  - `wsl_make_dw1.sh compare` reports **"Compiled binaries match with target binaries"**: the
    exe and all 15 overlays are byte-identical. That confirms the dump's code files, this
    `cc_mips.dll`, and the whole toolchain.
  - `make compare` only checks the exe and overlays. The integrity of asset files
    (`*.MMD`, `ALLTIM.TIM`) is not verified by it.
- **Then:** a raw dump of Digimon World (USA, SLUS-01032) → `dumpsxiso` into `work/dw1/disks/us`
  → `make regenerate` → `make` → `make compare`.

## 8. Confirmed from the DW1 disc data (`work/tools/dw1_probe.py`)

These items move from [I] to verified-in-data.

- **ALLTIM slots are 4bpp (`pmode 0`), 64 halfwords = 256 px wide, CLUT at (0, 488), 16
  entries wide.**
  - 168 of 180 slots are 256×128 with 16 CLUT rows (16,928 B).
  - The other 12 are smaller images or have fewer CLUT rows. All fit in `0x4800`.
- **TMD:** `id 0x41`, `flags 0` (relative offsets) on all 178 MMDs.
  - Primitive modes seen: `0x24–0x26` and `0x2C–0x2E` (flat textured), `0x34`/`0x36` and
    `0x3C`/`0x3E` (Gouraud textured, `0x36`/`0x3E` with semi-transparency), and `0x38`
    (untextured).
  - UVs over all models stay within u 0–255, v 0–127.
  - **CBAs in the files are absolute values from `0x7A00`** (Agumon uses `0x7A00`, `0x7A40`,
    `0x7A80` = CLUT rows 0, 1, 2), so the engine's `+ (clutPage - 0x7A00)` is a column shift.
  - TSB `0x5` (4bpp).
- **Untextured primitives:** only `TONO.MMD` has them (16, in object 0), and all come after
  the textured ones. So the `updateTMDTextureData` early break is safe when untextured
  primitives sit at the end of an object.
- **Budget across all 178 MMDs:**
  - Largest file is `ETEM` at 97,812 B.
  - Most objects, vertices and primitives are all in `MUGE`: 30 objects, 706 vertices, 713
    primitives.
  - Most vertices in one object: `SCUD`, 172.
- **Agumon (`AGUM.MMD`, 72,012 B):**
  - TMD: 20,460 B, 16 objects, 390 vertices, 412 primitives (278 GT4 + 134 GT3).
  - Animation block: 51,544 B. The table has **54 slots, 44 used, 35 unique animations**.
    None use scale channels. Lengths run from 9 to 67 frames.
  - Opcodes across those animations: 582 keyframes, 13 loops, **106 texture copies (`0x3`)** in
    35 of the 44 used slots, and 52 sounds.
  - A walker built from `anim.c`'s format parsed all 35 with no errors, which confirms §2.5.

## 9. Stage A and B1/B2 results (2026-10-10)

- **DW1 dump:**
  - `bin_edc_check.py`: all 154,131 Form 1 sectors have valid EDC. The 8,187 XA/STR sectors
    store no EDC.
  - `tim.py`: all 180 ALLTIM slots round-trip byte-exact.
  - `dw1_mmd.py`: all 178 MMDs and all 3,950 animation streams round-trip byte-exact.
- **New DW1 format facts:**
  - Every animation stream ends with a `0x0000` word. 99 files have 2 extra bytes of `0xCDCD`
    padding after their last stream.
  - Loop-start words carry a repeat count, not a frame number.
  - `TANE.MMD` has objects that share part of a normal block.
  - Two DW1 types have a `NULL` skeleton and no MMD file: 62 and 114.
  - **Quirk:** `tickAnimation` tests `word & 0x1000` at the start of each tick, which also
    matches `0x3xxx` (texture-copy) words. Generated streams must never put a texture copy at a
    frame boundary.
- **DW1 disc rebuild:** `wsl_build_disc.sh` with `TZ=UTC` gives a **byte-identical** copy of
  the original `.bin`. Without UTC, DST shifts some directory timestamps by 1 h.
  - `FILE_OFFSET_TABLE` quirks, the same on retail: the 4 STR movies store their size in raw
    2336-byte sectors; `PSX.EXE` and `NULL` entries have no file on the disc.
  - Replacement files get the original's mtime, so the A4 recolour changes exactly 1 sector
    (`ALLTIM.TIM` sector 27).
- **DW2 dump:**
  - All 196,426 sectors have valid EDC.
  - `dw2_extract.py`: the exe and all 3,675 files match `pack_manifest.txt`. The 3,641 data
    files are in `work/extracted/dw2/`.
- **DW2 names:** digits `0x00–0x09`, `A–Z` = `0x0A–0x23`, `a–z` = `0x24–0x3D`, terminated by
  `0xFF`. IDs 3–8 follow DW1's type order (Agumon, Betamon, Greymon, Devimon, Airdramon,
  Tyrannomon).
- **DW2 textures, now verified:**
  - 4bpp model textures are 128×256. **The palettes live in image rows 252–255**: rows 253 and
    255 repeat 252 and 254 with the STP bit set, for `clutRow = 1`.
  - The TIM's own CLUT block (declared 256×1, actually 16 entries) is a generic dummy.
  - Primitive CLUT values `0x3F00`/`0x3F80`/`0x3F81` are offsets from the slot's position. UVs
    use v 0–239.
- **DW2 Agumon (model `0x5C`) is DW1 Agumon reused:**
  - 16 bones = DW1's 16 mesh objects in depth-first order, with the same per-bone vertex counts.
  - Every part has the same shape scaled ×5.11 (< 1 % error); only the bone frames and vertex
    order differ.
  - The texture is DW1's art repacked into 128×256.
  - Most DW2 species that also exist in DW1 share DW1's skeleton structure.
- **DW2-only species whose bone structure exactly matches a DW1 skeleton:** Veedramon,
  Zudomon and Triceramon (Greymon family, 20 bones), and Apemon (Meramon family, 15 bones).
  - **Veedramon** (id `0x80`, model `0x087`): 429 verts, 493 primitives, 4bpp; 19 primitives
    cross v = 128.
  - Its estimated TMD (≈ 23.5 KB) is over Greymon's in-place budget (21.1 KB), so it needs the
    relocation fallback.

## 10. Stage B2 and C results: Veedramon in DW1 Greymon's slot (2026-10-10)

- **DW2 posing (`dw2_model.py`) is verified.** Veedramon and Greymon render correctly
  (`render_preview.py`). That confirms:
  - pose records are `0x18` bytes, with world = parent × local;
  - the parent comes from the depth stack;
  - palettes are read from image rows;
  - UVs are `/128`, `/256`.
- **PsyQ `RotMatrix`, read from `asm/us/main/psyq/libgte.s`:** R = Rx·Ry·Rz, 4096 = 360°.
  DW1 Greymon's bind pose (animation 0 start, `SKELETON_GREYMON`) renders correctly and
  matches DW2 Greymon.
- **DW2 bone-local frames are DW1's ×5.11.** Tested on Greymon: "scale only" has 0.38 % error;
  the world-rotation hypotheses have 33 % and 146 %.
- **Veedramon uses Greymon's rig.** The depth signatures are identical. 16 of 18 bone lengths
  match Greymon's exactly; only bones 6 and 9 (hands) are shorter (×0.83 and ×0.73).
- **Converter `dw1_skin_from_dw2.py`:**
  - Bones map 1:1 in depth-first order; vertices are divided by 5.11; normals are unit 4096 in
    both games.
  - Hand vertices get a joint fix. Roots are excluded: in the DW2-Greymon control their offsets
    come from pose, not rig.
  - Texture: left half = DW2 rows 0–127, right half = rows 112–239. All 493 primitives place.
    13 palettes map to CLUT rows 0–12.
  - Primitives are written as GT4 `0x3C` and GT3 `0x34`, with TSB `0x5`.
  - 161 texture-copy ops are stripped from Greymon's 40 animation streams.
  - **Control oracle:** converting DW2 Greymon reproduces DW1 Greymon's vertices to within 1.41
    units.
- **Veedramon output:**
  - `GREY.MMD`: 96,512 B (TMD 24,216 B, 429 verts, 536 normals, 493 primitives). That's over
    the 94,208-byte sector allocation and under the 97,812-byte largest-retail cap.
  - The ALLTIM slot is 16,928 B.
- **Relocation:**
  - The new MMD is added at the end of the disc as `VEED.MMD`, at LBA 162,168 (`0x27978`),
    48 sectors. No other file moves.
  - The `GREY.MMD` table entry is repointed to `{0x27978, 0x17900}` through the decomp
    (`wsl_build_exe_patched.sh`). The exe differs from retail in **exactly the 5 bytes of that
    entry** (offset `0x8FEC4`). The overlays are identical.
  - Patches are kept in `work/patches/*.diff`, and the decomp source is restored after each build.
- **Disc images (gitignored):**
  - `work/out/veedramon/veedramon.bin/.cue`: the real mod (table change only).
  - `work/out/veedramon_test/veedramon_test.bin/.cue`: also makes a new game start with type 5,
    so Veedramon appears straight away. This adds 2 more exe bytes: the `partnerId` constants in
    `main()` (`main.c:3389-3392`).
  - The disc check reports only the intended changes: exe sectors, `ALLTIM.TIM` sectors 45–53,
    the volume descriptor, the root directory entry, and 48 appended sectors.
- **Verified starters:** a new game gives Agumon (3) or Gabumon (`0x11`) depending on PStat
  `0xFE`. A save stores `PARTNER_ENTITY` type, and loading calls
  `initializePartner(SAVED_STATE.partnerType)`.
- **Emulator:** PCSX-Redux nightly 27141 (2026-10-10), unpacked to `work/vendor/pcsx-redux/`.
  - It runs in portable mode with data in `work/vendor/pcsx-redux-data/` (memory cards, log) and
    uses its bundled `openbios.bin`.
  - `work/tools/run_redux.ps1 <cue>` launches it.
  - OpenBIOS boots `veedramon_test.cue` into the game. The log shows `SLUS_010.32` executing,
    the pad, CD and memory-card drivers starting, and 2 `CdRead: retry` lines early in boot that
    don't repeat.
- **Playtest (user, 2026-10-10):** `veedramon_test` starts a new game with Veedramon as the
  partner, and it is seen in the field. **Battles have not been tested yet.**
- **Known proof-of-concept limitations:**
  - No eye blinking: DW1 texture copies are stripped, and DW2 blink parts aren't converted.
  - The flattened-status sprite area shows Veedramon texture.
  - Name, stats and techs are still Greymon's.

## 11. Free Digimon slots (for a new species without growing the 180 table)

- **Type 62, `WEREGARURUMON` (cut content).**
  - `DIGIMON_DATA` keeps its name, but boneCount, radius, height and level are all 0. The
    skeleton is `NULL` and the file stem `"wEAG"` has no MMD on the disc.
  - Its partner rows are filled in:
    - `EVOLUTION_REQS[62]`: 400 MP, defense, speed and brains; ≤ 3 care mistakes; 49 techs.
    - `EVOLUTION_STATS_GAINS[62]`: +6000 HP, +3000 MP, and so on.
    - `EVOLUTION_PATHS[61]`: from Leomon, Garurumon, Frigimon and Mojyamon.
  - **No Digimon's "to" list contains 62, so it can't be reached.**
  - ALLTIM slot 62 holds an unrelated texture that looks like a human character.
  - It is in the partner range (< 66), so all the 66-row partner tables have a row for it.
- **Type 114, `UNKNOWN`:** an empty placeholder (no skeleton, no MMD, level 0).
- **Per-type tables found by size:**
  - 180 rows: `DIGIMON_DATA`, `DIGIMON_SKELETONS`, `PTR_DIGIMON_FILE_NAMES`, and
    `ORIGINAL_DIGIMON_TYPES` (NPC-duplicate → original map; −1 for 62 and 114).
  - Partner tables (66 rows unless noted): `RAISE_DATA`, `EVOLUTION_STATS_GAINS`,
    `DIGIMON_VLALL_SOUND_ID`, `EVOLUTION_REQS` (63) and `EVOLUTION_PATHS` (62, indexed type−1).
- **Hard-wired limits:** `model.c` rejects types ≥ `0xB4`. `ALLTIM.TIM` has exactly 180 slots.
  `FILE_OFFSET_TABLE` has no spare rows; the dead `PSX.EXE` row is the only reusable one, and
  its name string has room for 7 characters, e.g. `VEE.MMD`.
- **Not yet traced:** other places keyed by type (battle AI, finishers, cards, medals, the
  raised-Digimon flags at trigger `0xC8 + type`).

## 12. Audit for new raisable partners with types ≥ 180 (G1 input)

- **Partner tables indexed directly by type:**

  | Table | Uses | Rows |
  |---|---|---|
  | `RAISE_DATA` | 83 | 66 |
  | `EVOLUTION_REQS` | 20 | 63 |
  | `EVOLUTION_PATHS` | 10 | 62, indexed type−1 |
  | `EVOLUTION_STATS_GAINS` | 6 | 66 |
  | `ITEM_TAKE_DISTANCE` | 5 | 66 |
  | `DIGIMON_VLALL_SOUND_ID` | 3 | 66, behind a `type < 66` check |

  `DIGIMON_DATA` is used 337 times across 50 files (plain index).
- **Signed 8-bit types in the evolution code:** `EvolutionPath` uses `int8_t from[5]/to[6]`
  (`0xFF` = none). `evolution.c` walks it with `int8_t *targetPtr`, compares with `-1`, and
  passes `int8_t target` to `calculateRequirementScore` (`evolution.c:24`, `:691-735`). This must
  become unsigned for types ≥ 128.
- **Hard-coded partner-range loops (feature limits, not breakage):**
  - Evolution chart: 62 fixed boxes (`game_menu.c:1777, 2931`; `EVO_CHART_BOXES`).
  - Partner voice: types 1–65 only, otherwise sound 15 (`sound.c:674`).
  - "Raised all" medal: types 1–61 (`tamer.c:726`).
  - `setDigimonRaised` only stores types < 63.
  - The card loops (66 cards) and the jukebox (63 entries) aren't per-type, so they're unaffected.
- **Heap:** 192 KB, from `_end` 0x801BFB64 to 0x801EFF00 (stack 64 KB below 0x801FFF00). It
  holds NPC models (`malloc3`), entity data and so on. **`handleNullModel` is empty, so a failed
  model allocation leads straight to `readFile` into NULL.**
  - Every byte the exe grows comes out of the heap, so per-species data must stay compact. Filler
  rows (66–179) in the partner tables would cost about 10 KB, so a remapping macro is used instead.

## 13. G1 progress (2026-10-10)

- **Shiftability:**
  - The linker scripts place main-exe files sequentially; only the header and the overlays (all
    below `0x80090000`) are pinned.
  - The PS-X EXE header (`main_TEXT_START`, `main_ROM_SIZE`, `main_SBSS_START`) and `_end` (the
    heap start) come from linker symbols.
  - Raw addresses in the leftover asm data point only to the overlay area or the stack.
- **Shift test:** `DIGIMON_DATA` grew by one entry, so later data moved by `0x38`. All 15
  overlays also change (same sizes) and must go on the disc with the exe.
  - **User playtest of `g1_shift`:** food, NPCs, the gym, training, a battle and feeding all
    worked, so a shifted build plays normally.
- **The US disc's `SHOP_REL.BIN` is a leftover from another release.** None of its 421 calls lands
  on any of the 6,728 US functions. US runs its shop code from the main exe, and the file loads
  into a fixed region, so it needs no rebuild.
- **G1 sources:** `work/tools/g1_patch_sources.py` applies to a clean tree.
  - 111 partner-table index sites go through `PARTNER_ROW()`.
  - Evolution path entries become `uint8_t`, with `EVO_PATH_NONE`; `calculateRequirementScore`
    takes `int32_t` target and currentBest.
  - The chart only uses IDs 1–62 (`EVO_CHART_ID_OK`).
  - Type 180 "Veedramon" is a copy of Greymon's data rows, on `SKELETON_GREYMON`, file `VEED.MMD`.
  - Betamon gains it as an evolution target (Agumon's 6 slots are full).
  - `ALLTIM.TIM` grows to 181 slots, appended to the disc as `ALLTIMX.TIM`, with the table entry
    repointed.
- **Build:** the exe is 679,936 B (332 sectors, +2), so it moves to the end of the disc and a
  330-sector dummy keeps `MMM.DAT` in place (`dw1_disc.py` `MOVE:`).
- **Heap:** G1 costs 3,408 B (192 → 189 KB). About 3.1 KB of that is one-time `PARTNER_ROW`
  code; each further species should cost only its table rows.
- **User playtest of `g1_test`, round 1:**
  - Working: Veedramon as the partner, its name, care actions, training, battles running,
    the evolution chart (no crash), save and load.
  - Broken: no tech effect or voice in battle, and the condition bubble drawn at the model's
    lower right.
- **Root cause: `getOriginalType()`** (`map.c:5808`) returns −1 for types > `0xB0`. Its 8 callers
  are all cosmetic:
  - `CONDITION_FX_OFFSETS[177]` (bubble anchor: bone + offset);
  - `BTL_`, `STD_` and `VS_AURA_PROJECTILE_TYPES[129]`;
  - `BTL_`, `STD_` and `VS_checkTechCompatibility`. **Each tech's EFE script lists the Digimon
    types allowed to use it, with a bone offset, and the effect is cancelled when the type isn't
    listed.**
- **Fix:** `ORIGINAL_DIGIMON_TYPES[180] = 5`, plus `getOriginalType` accepting new types, so
  Veedramon borrows Greymon's cosmetic data (same rig).
  - New `TEMPLATE_TYPE()` for the other per-type tables: `TRN`/`TRN2_TRAINING_ANIM_IDS[67]` and
    the VS sprite icons and palettes (`(type-3)%32`, `DIGIMON_SPRITE_CLUT[68]`).
  - **Future species with their own skeletons** will need their own rows in
    `CONDITION_FX_OFFSETS` and the aura tables, and **an entry in every EFE file for the techs
    they use**. The EFE format hasn't been studied yet.
- **User playtest, round 2:** the bubble is fixed and care sounds work. Tech effects play, but
  the partner did not animate when attacking.
  - **Cause: only the test starter.** A partner's equipped techs are animation IDs
    (`0x2E + slot` in `DIGIMON_DATA[type].moves`, `btl/battle_main.c:2393`). `initializePartner`
    (`partner_impl.c:472`) only gives types 3 and `0x11` their first tech, so a type-180 starter
    had tech animation 0 (idle).
  - `VEED.MMD` has all of Greymon's tech animations (slots `0x2E`–`0x3A`).
  - Fixed in `--test-starter` (Spit Fire, like Agumon). **A save made with the old test disc keeps
    the broken tech; start a new game.**
- **User playtest, round 3:** battle animations, getting hit and the bubble position all work.
  **G1 field and battle: pass.**
- **Evolution test (`g1_evo` disc):** built with `--evo-item-test`, so Grey Claws (item `0x47`,
  `EVOLUTION_ITEM_TARGET[0]`) evolves a Rookie into type 180, with the normal starter.
  - `work/tools/redux_give_item.lua` (launched with
    `run_redux.ps1 -Lua ... -LuaPrelude "DW12_INVENTORY=0x8013E260"`) draws a "dw12 test" window
    with a button that adds the item. It mirrors the game's add-item code (types/amounts/names
    arrays; size byte at +90).
  - `INVENTORY` is at `0x8013E260` in this build (retail `0x8013D474`).
  - Redux's Lua: `PCSX.getMemPtr()` (offset = address & `0x1FFFFF`) and a global
    `DrawImguiFrame()`. Every `Begin` needs an `End` even after a Lua error, or ImGui reports
    "Missing End()".
- **User playtest, evolution round 1:** Grey Claws started the evolution, which **froze at the
  white flash**.
  - **Cause:** DW1 has **two file-lookup systems**.
    - Sync loads (`readFile`, `readFileSectors`) use `FILE_OFFSET_TABLE` (filename only).
    - The async queue (`addFileReadRequestPath`, `file_queue.c:109`) uses
      **`CdSearchFile` with the full ISO path**.
  - `loadMMDAsync` (evolution, reincarnation) asked for `\CHDAT\MMD6\VEED.MMD;1`, which doesn't
    exist. The queue retries forever, and `EVL_tickEvoSequence` busy-waits on it at frame `0x11C`
    (`evl/evl.c:485`).
  - **Fix (permanent G1 change):** `loadMMDAsync` passes the `FILE_OFFSET_TABLE` sector and size to
    `addFileReadRequest`, so the queue skips `CdSearchFile`. This is equivalent for retail types,
    since all 817 entries match the ISO.
  - Overlays also load by ISO path (`utils2.c:377`), so a moved overlay must keep its root
    directory entry (`MOVE:` does). EFE, sound and script loads use ISO paths too, but only for
    unchanged files.
  - **Symbol addresses shift with every code change.** Re-read `INVENTORY` from the ELF before
    each test (it went `0x8013E260` → `0x8013E270`).
- **User playtest, evolution round 2:** **Agumon → Veedramon by evolution works.** But the field
  voice (petting, idle) was silent after evolving. Scold and battle sounds worked.
  - **Cause:** `loadVLALL` (`sound_async.c:269`, called by evolution and reincarnation) has its own
    `idx <= 0x41` check, so it fell back to sound bank `0xF`. Fixed with `PARTNER_ROW`, like
    `loadPartnerSounds`. `INVENTORY` is now at `0x8013E290`.
- **User playtest, evolution round 3:** voices work after evolving. **G1 has passed every
  check:**
  - type 180 as starter and by evolution, with its name, care, sounds and training;
  - battle animations, tech effects and voice;
  - bubble position, evolution chart, save and load.
  - The clean source change is in `work/patches/g1.diff` (no test flags). The disc layout is in
    the `g1_test` / `g1_evo` build commands (`--veed`, `--alltim`, `--size`, `--file`, `MOVE:`).
- **Overlay growth:** EVL, TRN and TRN2 grew within their sectors (`--size` fixes their table
  sizes). `VS_REL.BIN` outgrew its 65 sectors by 4 bytes, so it's moved to the end (sector
  163,845) with `--file`.

## 14. G3: animation converter and 17 new species (2026-10-11)

- **Converter (`dw1_anim.py`).** It decomposes each DW2 pose matrix into scale (column lengths)
  and Euler angles for DW1's `RotMatrix` (R = Rx·Ry·Rz), resamples to the DW1 template's frame
  count, and encodes keyframe records. `play()` is a port of `startAnimation`/`tickAnimation`
  (truncating division, momentum remainders), so every encoded stream is checked by simulation.
  - **Euler continuity:** R has two solutions, (x, y, z) and (x+180°, 180°−y, z+180°). Picking one
    per frame flipped bones by ~180° near ±90° pitch, which inflated size and error. Each frame now
    takes the solution nearest the previous one. Remaining large steps (up to ~1,000 units/frame)
    are real fast motion in 30-frame DW2 anims.
  - **Encoder:** per bone it tries three channel groupings (each channel alone, scale/rot/loc,
    everything) and keeps the cheapest; records cost 4 B + 2 B per value. Tolerances: rot 6
    units (0.5°), loc 1, scale 40/4096.
- **Species builder (`dw1_new_species.py`).**
  - It keeps the template's anim slot layout: timing, loop structure, root (bone 0) motion and
    sounds come from the template; body motion comes from DW2.
  - Complex template streams (nested control flow) and `"static"` slots hold the idle pose under
    the template's control flow, except selected reaction slots. Slot `0x19` uses a head/body-aware
    map and is flattened to a sampled loop. The same map is assigned to slots `0x0C` (normal scold)
    and `0x0D` (refused food), preserving their one-shot timing.
  - **Moveset** (`work/species/standard_moveset.json`):
    - DW2 animations: idle 0, cheer 10, hit 20–22, the four skill casts 50–80, attack 90, faint 100.
    - DW1 one-shot filler slots stay static.
    - **4 tech slots:** the template's first three techs plus its finisher. `DIGIMON_DATA.moves`
      lists the same four, since the slot is `0x2E + index` (`initializePartner`/evolution set
      `moves[0] = 0x2E`; `moves[3]` = the last list entry in 0x3A–0x70). Agumon's 8 tech slots
      took ~40 KB.
  - **Result:** all 17 species fit the 100,352 B partner buffer **at full tolerance**
    (49–93 KB, max rotation error 7.3/4096 turns ≈0.64°, max location error 2.17 units).
- **Tech effects pin bone ids.**
  - Each EFE tech script lists `{type, boneId, x, y, z}` (`BTL_checkTechCompatibility`), looked up
    via the template type. An effect spawns at that template bone id **on the new skeleton**.
    Veemon's bone 4 was a foot; Agumon's is the head.
  - `efe_bones()` heuristically scans `EFEDAT.EFE` for these lists. Ids ≥ the template's
    boneCount are noise; `calculateBoneMatrix` clamps those to 0 anyway.
  - The builder then renumbers the new skeleton so the bone nearest each pinned template bone
    (idle pose, height-normalised, x weighted ×3) gets that id.
  - Bone order is free: rendering uses `GsGetLws`, which walks the parent chain. The offsets are
    in the template bone's local frame, so the effect position is approximate.
  - Templates whose EFE bones exceed the new bone count were swapped: Flamedramon → Tyrannomon,
    Dolphmon → Whamon.
- **Status bubble.** `CONDITION_FX_OFFSETS` grows to `NUM_DIGIMON`. Types > 180 use their own
  row: bone 0, (0, −(height+24), 0), which puts the bubble above the head.
- **Source patch (`g3_patch_sources.py`, after G1):**
  - types 181–197;
  - `DIGIMON_DATA` = the template row with its own name, boneCount, radius/height (idle-pose
    bounds) and the 4 techs;
  - `SKELETON_DW12_*`, file names, `ORIGINAL_DIGIMON_TYPES` = template;
  - partner rows, voice banks, requirements and stat gains copied from the template;
  - no evolution paths yet (G4).
  - `--evo-item-test`: items 0x47–0x58 → types 180–197, with the level check skipped for new
    types.
  - SaberLeomon is DW2 ID `0xCD`, DW1 type 197 (`SABR`), using Garurumon/type 22 as its
    animation and tech-effect template. It has 23 bones, 39 nonempty animation slots and a 69,884 B
    MMD (23,440 B TMD), below the 100,352 B partner buffer. The user reports its other runtime
    behavior works.
  - Shared edit helpers now live in `dw1_src_edit.py`; G1 output is unchanged (diff verified).
- **Disc.** A new root directory entry costs ~58 B, and G1 left 110 B in the root directory's
  single sector. 18 more entries grew it to 2 sectors and **shifted every file on the disc**.
  - All new MMDs (including `VEED.MMD`) now go in one sector-aligned container, **`DW12.BIN`**.
    `FILE_OFFSET_TABLE` points inside it; MMDs are only ever found through the table (G1 fixed
    the async path).
  - `dw1_disc.py verify` accepts entries inside `CONTAINERS`.
- **Build (`g3_build.py <name> [--evo-item-test]`):**
  1. ALLTIM grows to 198 slots; `DW12.BIN` is packed.
  2. Sectors are laid out from 0x27978.
  3. The G1 and G3 patches are applied.
  4. The exe is built in WSL; overlay sizes are re-measured until stable.
  5. The disc is built and verified, and every MMD is read back from the image.
  - Rebuilt `g3_test` with SaberLeomon and the scold-map update: disc verifier reports 0 problems;
    exe 684,032 B (334 sectors); overlays EVL `0x9030`, TRN `0x6CFC`, TRN2 `0x5590`, VS `0x20804`;
    all 18 MMDs read back at their table sectors. `INVENTORY` = `0x8013F1AC` in this build's ELF map.
- **Test helper:** `redux_give_item.lua` takes `DW12_ITEMS` (one button per item);
  `work/out/g3_test/items.lua` lists the 18 test items, ending with SaberLeomon at item `0x58`.
- **User playtest (2026-10-11):** Before the reaction-slot rebuild, SaberLeomon held its idle pose when the user triggered scolding.
  Code inspection found three paths: `tamerTickPraiseScold` requests slot `0x0C` for normal
  scolding and `0x19` when `ITEM_SCOLD_FLAG == 1`; `partnerTickFeedItem` requests slot `0x0D`
  when food is refused. The previous build only remapped `0x19`; `0x0C` used the generic limb map
  and `0x0D` remained static. The moveset/converter now use the head/body-aware reaction map for
  all three slots while retaining one-shot timing for `0x0C` and `0x0D`. After rebuilding, the user
  confirmed SaberLeomon's scold animation works.
- **Happy-idle follow-up (2026-10-11):** The user reported SaberLeomon froze during happy idle
  noises. `partner.c:updateConditionAnimation` selects slot `0x05` at happiness ≥ `0x1F` and slot
  `0x07` below `-0x1E`. The first fix head/body-retargeted these slots. The user confirmed SaberLeomon
  now plays both gestures, but reported Gizamon and Crabmon clips looked broken and Gazimon's angry
  idle kept rotating. **Cause verified in code:** Betamon/Gabumon slots `0x05`/`0x07` contain finite
  internal loops (repeat count 3); the earlier converter wrapped the flattened clip in an endless loop.
  DW1's `partnerTickNormal` returns animations `0x05`–`0x07` to idle when the animation is not marked
  looping (`partner.c:912–915`). The converter now preserves these finite clips as one-shots and only
  uses infinite loops for slots explicitly listed in `retarget_complex_loop_slots` (`0x19`).
- **Species scold follow-up:** The user reports normal scold is missing on Gizamon/Crabmon, while
  Gazimon scold works. Their common template is Betamon (type 4). Its normal scold source `0x0C`
  produced little visible motion after retargeting; the visibly expressive scold variant is `0x19`.
  For template 4 only, output slot `0x0C` now uses source slot `0x19`, retargeted as a one-shot. This
  is based on the preview; runtime confirmation is pending. The user reports Crabmon's angry idle
  works, its happy idle looks broken, and Gizamon's regular idle also looks broken. The regular idle
  slot `0x00` remains the DW2 idle and was not changed; clarify whether “idle” refers to that or the
  happy emote.
- **Build and test speed:** `g3_test` was regenerated and rebuilt after these changes. The disc
  verifier reports 0 problems and reads all 18 MMDs back from their table sectors. Largest output
  RAID.MMD is 100,222 B, 130 B below the 100,352 B partner buffer. PCSX-Redux's local config now has
  `gui.ShowMenu=true` (the menu had been hidden); use File → Save state slots / Load state slots to
  repeat tests on the same disc build. For later disc builds, use the in-game memory-card save so
  the new executable and assets load normally, then make a new state for that build. Slot `0x06`
  remains unclassified; it is absent from the Garurumon template and no direct C setter was found.
- **Previews:** `species_pose_preview.py <dir> <slot> <tick>` renders a built MMD by playing its
  encoded stream through `play()`.
- **Mood/scold follow-up (2026-10-11):** The user reported Gizamon freezes on scold, its happy and
  unhappy emotes fail, and Crabmon's unhappy emote improved but leaves its mouth open through a
  spin. A code check found that template 4 (Betamon) mood clips have finite internal repeats: slot
  `0x05` has a 29-frame header but 69 executed ticks, and `0x07` has a 53-frame header but 65
  executed ticks. The converter had simulated only the header count, truncating the pose before its
  actual end; it also retained root motion and sound events at unexpanded frame positions. The
  finite-complex path now simulates through completion, bakes the full root track, and repeats sounds
  at their expanded timeline positions before writing a one-shot clip.
- **Gizamon mood donor:** Offline retarget previews showed Betamon's happy/unhappy clips were weak or
  distorted on Gizamon. Only DW2 species ID `0x84` (Gizamon) now borrows slots `0x05` and `0x07` from
  DW1 Gabumon/type 17; Gizamon still uses Betamon/type 4 for its model palette, stats/template data,
  and other animation slots. Crabmon keeps Betamon for its mood slots; the expanded `0x07` now
  reaches the closing pose. These judgments are based on offline previews; in-game confirmation is
  pending.
- **Betamon-template normal scold:** The earlier override made slot `0x0C` borrow Betamon's infinite
  slot `0x19` loop and emit it as a one-shot; this mostly held the mouth-open pose and did not work
  well in-game. The override has been removed. Gizamon and Crabmon now retarget Betamon's native
  one-shot slot `0x0C` using the head/body-aware map. Runtime confirmation is pending.
- **Updated G3 image:** `work/out/g3_test/g3_test.cue` and `.bin` were regenerated. The disc verifier
  reported 0 problems, and all 18 MMDs read back byte-identically from the image. `INVENTORY` remains
  `0x8013F1AC` in the ELF map. Animation-only rebuilds continue to use the existing memory-card save;
  no new game save is required.
- **Gizamon scold follow-up (2026-10-11):** The user reports Gizamon's unhappy/angry idle now works,
  while normal scold initially froze. Its working `0x07` clip comes from Gabumon/type 17, while `0x0C` still
  came from Betamon/type 4. Gizamon's `0x0C` now selects Gabumon slot `0x07` as its source, using the
  same head/body-aware retarget path, so the generated `0x0C` clip is identical to the working `0x07`
  clip. The rebuilt GIZA MMD maps both slots to animation index 6 and the streams compare byte-identically.
  This is species-specific; other Digimon's scold mappings are unchanged. The updated `g3_test` disc
  passed its structural verifier with 0 problems, and all 18 MMDs read back from their table sectors;
  the user has now confirmed Gizamon's scold and happy idle look good in-game; together with the
  previously confirmed unhappy idle, all three tested reactions work.
- **Crabmon/Gazimon mood follow-up (2026-10-11):** The user confirmed Crabmon's happy/unhappy emotes
  and normal scold, and Gazimon's unhappy idle, work in-game. The shared mood/scold checklist now moves
  on to refused-food slot `0x0D` and flagged-scold slot `0x19`.

## 15. G4: evolution chart, requirements and tech lists (2026-10-11)

- **Design:** `work/species/g4_proposal.json` (source of truth), rendered to `work/species/G4_DESIGN.md` by
  `g4_design_doc.py`. DW1 reference data comes from `dw1_evo_data.py`, and the balance simulation from
  `g4_evo_sim.py`, which copies `calculateRequirementScore` and `get*EvolutionTarget` including both quirks below.
- **Verified rules (`evolution.c`):**
  - A target needs 3 of 4 points: care, weight ±5, stats, bonus.
  - Rookie and Champion choices take the qualifying target whose required stats average highest.
  - **Quirk:** `statTotal`/`statCount` only reset when a target takes the lead, so a losing target's average leaks
    into the next one's.
  - Ties keep the earlier target in the path list, so list order matters.
  - Evolution checks run once the timer is due, at timer ≥ 24 (In-Training), 72 (Rookie) and 144 (Champion)
    (`partner_impl.c`). (Corrected 2026-11-12, §30.100: not "on the hour"; once due, the check runs every frame.)
- **Bug found and fixed:** `hasDigimonRaised` (`script_common.c`) has no bound, while `setDigimonRaised` only
  stores types < 0x3F. For types ≥ 181 it read story trigger 0x200+type and could drop a new type from evolution
  ties. It now returns 0 for ≥ 0x3F.
- **Builder:** with the proposal, each tech in a species' list gets its own animation slot, timed like the
  template's animation for that tech. Techs the template doesn't have borrow the template tech of the same
  specialty with the nearest power. The four DW2 cast animations are cycled, with the finisher on DW2 anim 80.
  Precision is lowered on tech slots first (`tech_tolerance_factor`). All 17 fit; Veemon (body ×2) and Raidramon
  (×2.5) also lost a little body precision (≤1.4°).
- **`g4_patch_sources.py`** (run by `g3_build.py` after G3) writes:
  - levels, specialties and tech lists;
  - requirement rows (Rookie: highest-stat flags + In-Training `digimon`; Champion/Ultimate: minimums, HP/MP /10,
    flags 0x10 = care maximum, 0x01 = battles maximum);
  - stat gains;
  - evolution paths;
  - Devimon's new requirement row;
  - the raised-flag bound fix.
- **Path order:** original Digimon keep their own targets first, and new targets go after them, so original
  tie-breaks are unchanged. G1's Betamon → Veedramon moved behind Betamon's originals.
- **'from' lists:** 10 'from' entries didn't fit (`from[5]`). They are only used by the chart screen.
- **Readback check:** all 18 rows matched the proposal after patching.
- **User playtest, G4 round 1:** Koromon (weight 6, Speed 109) → **Veemon**; Veemon (Off/Spd 155, others under the
  Champion minimums, weight 20, 15 battles) → **Flamedramon**. The normal evolution rules work end to end.
  Problem: Flamedramon "keeps lying down during battles".
  - **Cause:** wrong DW2 clips in the battle-reaction slots. In `stag3000/fighter.c`, DW2 20/21 are hit hops (the
    game adds the hop; the clip alone tumbles flat), 22 is knocked to the ground, 90 is getting back up and 100 is
    fainting. They were used for DW1 0x22 (stun loop), 0x25 (block, `BTL` line ~2220), and 0x28/0x29 (hit from the
    front/back, the most common reaction).
  - **Fix:** 0x22/0x25/0x28/0x29 now retarget the template's own animations with the plain limb mapping (the
    body-aware one flung Flamedramon's legs up), and the airborne damping (`hop`) is limited to locomotion
    (`hop_slots`), because hits knock the template up and the damping sank the body.
  - **Check:** the lowest point of each reaction (as a share of idle height) now tracks the template for all 17
    species; Flamedramon's front hit is 80 % vs Tyrannomon's 76 %, previously 34 %.
- **User playtest, G4 round 2:** battle reactions work. Problem: Spit Fire came "from the top of the sprite".
  - **Verified:** Spit Fire's EFE list (block 2, list at +0x6E) holds `{type, bone, x, y, z}` entries, and the first
    entry for the type wins. Tyrannomon's is bone 3, offset (100, −45, 0), in that bone's own frame; its later
    (1, 2, 3) entries are never reached.
  - **Cause:** the new skeleton put the matching real bone at id 3, but DW2 bone frames are oriented differently, so
    the offset landed at 114 % of Flamedramon's height and only 9 units forward.
  - **Fix: tech anchors.** Each pinned id k is now an invisible bone (no mesh, constant pose), child of the matched
    real bone (which moves to the end of the skeleton). Its local rotation makes its world frame equal template bone
    k's at idle, so it follows the head and every borrowed offset points the template's way. Result: the spawn is at
    97 % of height and 109 forward, the snout tip (head mesh reaches 122 forward). Cost: one bone per pin (e.g.
    Flamedramon 20 → 21) and a few header words per animation. Veemon's tolerance went ×2 → ×2.5 and Raidramon's
    ×2.5 → ×3 to stay under the size limit.
  - **Not handled:** offsets aren't scaled to body size (they keep the template's lengths). Fine while template and
    new species are similar in size; check small/large pairs in game.
- **User playtest, G4 round 3:** Spit Fire spawns correctly ("looks good"). Flamedramon now passes: the
  evolution chain Koromon → Veemon → Flamedramon, battle reactions and tech effect position.
- **User playtest, G4 round 4 (three lines):** Gomamon → Dolphmon, Floramon → Kiwimon and DemiDevimon → Devimon all
  evolved. Floramon and Kiwimon were perfect.
  - **Reported:** Gomamon had no block or hit animation, a broken scold and no eating; Dolphmon had no scold;
    DemiDevimon's scold was off. The recipes also made the player *lower* a stat.
  - **Measured:** each animation's largest joint travel as a share of height, against the template's. Gomamon eating
    was 6 % vs 56 %, block 16 % vs 70 %, flagged scold 214 % (torn). Dolphmon and DemiDevimon emotes were 12–47 %.
  - **Causes:**
    - `_limbs` reads Penguinmon's beak and crest as arms, so Gomamon's flippers followed the beak.
    - DemiDevimon's wings are loose root-level bones that no mapping covered.
    - Whole-body motion didn't transfer to body plans without matching limbs.
  - **Fixes (`dw1_new_species.py`):**
    - **`structural_mapping`:** the head is the largest mesh in the top 55 %; arms are side branches outside the head
      and legs; legs as before; root-level head and body parts ride rigidly on the template's main body bone (tuple
      entries `(rotation source, attachment bone)` in `retarget`).
    - **`rigid_body_mapping`** (limbs plus body).
    - **Per-slot automatic choice** for emote and battle slots (not locomotion or techs): try the configured mapping,
      then structural, plain, special and rigid. The first whose motion is within 50–160 % of the template's wins,
      else the closest. Results go in meta `retarget_choice`.
    - A "free" variant (root-level parts copy their template bone's position) tore DemiDevimon apart, so it was
      dropped.
    - **Per-slot animation donors** (`template_slot_donors_by_dw2`) chosen by test builds:
      - Gomamon: Palmon/Betamon for 0x07, 0x0D, 0x19, 0x25;
      - DemiDevimon: Kokatorimon/Biyomon for 0x05, 0x07, 0x0D, 0x19, 0x22, 0x25;
      - Dolphmon: Seadramon for 0x05, 0x08, 0x0C, 0x0D, 0x19.

      Voice, techs and effects stay with the main template.
  - **Result:** Gomamon, Dolphmon and DemiDevimon are now within range for every emote/battle slot, except
    DemiDevimon 0x19 (subtle but intact). A visual check showed Dolphmon's scold head stays attached.
  - **Still outside the range, not reported by the user:** Kiwimon, Candlemon and Apemon have a few. Gizamon's
    1.9× moods were confirmed fine in game earlier, so the range is only a heuristic.
  - **Design:** Champion stat requirements now follow their source Rookies' stats:
    - Dolphmon: MP + Def;
    - Kiwimon: MP + Spd;
    - Raidramon: HP + Spd;
    - Devimon: Off + Brn.

    Natural recipes (no stat lowered) give the intended Champion in the simulation. Balance is unchanged in range.
- **User playtest, G4 round 5:** Gomamon now works (eating, scolds, block, hits); Dolphmon's scold and DemiDevimon's
  scold work ("perfect").
- **User playtest, G4 round 6 (Ultimates):** SaberLeomon "perfect". Triceramon had no block movement and no
  happy or sad idle emote.
  - **Cause:** Monochromon's versions raise or lower the head by bending the neck (chest → neck → head). The
    structural mapping copied only the head bone, so only a small body lunge came through. The motion check
    measured the whole body, so the lunge passed it.
  - **Fix (opt-in, `head_check_by_dw2` in the moveset, Triceramon `0xcb` only):**
    - The `neck` mapping (structural + neck chain mapped by fraction) is tried first.
    - The motion check also requires the head mesh centre's travel *in the torso's frame* to be within 50–160 %
      of the template's.
    - Renders: Triceramon lowers its head and horns to block and raises its head with an open mouth when happy,
      like Monochromon.
  - **Not global:** applied to every species, the head reading reshuffled confirmed species (head detected on
    different parts, readings of 9–17×). Off by default; confirmed species were rebuilt and checked identical
    (Gomamon, Dolphmon, DemiDevimon choices unchanged).
- **User playtest, G4 round 7:** Triceramon's block and happy/sad emotes "perfect". Both Ultimates are now confirmed.
- **Test aid:** `g3_build.py` writes `work/out/<disc>/redux_prelude.lua` (symbol addresses, item list, levels and
  names). `redux_evo_test.lua` adds a "dw12 evolution test" window with ± controls for stats, weight, care mistakes,
  discipline, happiness, battles and the evolution timer, plus "evolution check at the next hour".
  `INVENTORY` = 0x8013F1DC, `PARTNER_PARA` = 0x8013A1C8, `PARTNER_ENTITY` = 0x80157510 in this build.

## 16. G5: evolution chart page 2 (2026-10-11)

- **Chart code (`game_menu.c`):**
  - `EVO_CHART_BOXES[62]` holds a 16x16 icon cell per box in `ETCDAT/SBOY.TIM` (VRAM (512, 256), tpage 0x18,
    16 palettes at (112, 488+k); the chart uses 0..4).
  - The overview draws only coloured frames per level, with no text headers, so a page can have its own layout.
    The detail view prints the level name from `DIGIMON_DATA.level`.
  - Icons only show for raised Digimon (`hasDigimonRaised`), and the detail view only opens for them.
- **Raised flags:** `setDigimonRaised` stores triggers 0x200+type for types < 0x3F only.
  - New types now use **triggers 0x2D1 + (type − 180)** (room for 44 types). That range is the 44-trigger run that no
    SCN script sets, clears or tests (opcodes 0x1C/0x1D, IF conditions, compare-date) and that no C code or data
    table (chests, Birdramon transport, map light, cups, items 0x180+, medals 0x16C+, prosperity 0xC8+) touches.
  - This is a conservative scan, not proof.
- **Icons (`chart_icons.py`):** each new type is rendered small (`species_icon.py`; Veedramon from G1's VEED
  files) and fitted to the best of SBOY's 16 palettes, with a dark outline.
  - Placement: 12 go in the sheet's empty cells (u 64..255, v 160); 6 go over the first medal pictures
    (u 0..95, v 176). `dw12ChartIcons()` uploads them while the chart tab is open (`renderPlayerMenu`) and restores
    the saved medal pixels on another tab or when the player menu closes (`tickTriangleMenu`).
  - Preview: `work/out/previews/chart_icons_page2.png`. Mushroomon's icon is weak (pink blob); it is a candidate
    for hand-drawn art.
- **`g5_patch_sources.py`** (run by `g3_build.py` after G4):
  - **Page 2:** L1/R1 switch pages on the chart tab. Page 2 has Rookie/Champion/Ultimate frames in the original
    colours, 2+2+1 columns, and its own cursor movement (nearest box in the pressed direction).
  - **Detail view:** `EVOLUTION_PATHS[PARTNER_ROW(id) - 1]`, `dw12ChartBox(id)` for icons of any type, and a CLUT of
    0x7A07 + 0x40·palette.
  - `drawEvoChartStrings` takes an `int32_t` (it was `int8_t`, which negated types ≥ 128).
  - `EVO_CHART_ID_OK` → `dw12ChartIdOk`.
- **Build notes:**
  - MWCC here requires a prototype before every new function (the errors only read
    "string 10000:79 not found").
  - The linker script discards new `.bss`, so new buffers need an initializer.
  - Exe 688,128 B (336 sectors). `INVENTORY` = 0x801407F8.
- **Saves:** evolutions done before this build never recorded raised flags for new types, so their boxes start
  empty. Each new evolution records them.

- **User playtest, G5:** page 2 appears with L1/R1, icons show after evolving, Koromon's detail lists Veemon, and the
  medals tab is intact after the chart. **G5 passes.**
- **Flamedramon's happy emote (0x05) "froze".** The data moved, but Tyrannomon's version is a neck-stretching roar
  with an open mouth and tail swing. Flamedramon's retarget moved only its arms, and since the emote replaces the
  breathing idle, it looked frozen. The head check and neck mapping (head motion 0.48×) didn't help.
  - **Fix:** a per-species slot source (`slots_by_dw2`) makes 0x05 use **DW2 anim 10** (Flamedramon's own cheer),
    with timing, root motion and sounds still from the template.
  - **`blend_in`: 6:** override clips ease in from the idle pose, because DW2 10 starts mid-crouch.
  - `head_check_by_dw2` also accepts species → slot lists (now only Triceramon "all").
- **"Flamedramon freezes" diagnosed with `redux_anim_log.lua`.** It writes `work/out/<disc>/anim_log.txt`: every
  change of the partner's animation id or playing bit, the frames reached, and the partner state-machine variables;
  if a playing animation stops advancing, also the CPU pc and ra. Addresses come from `DW12_SYM` in the prelude.
  Lua `print` goes to Redux's console, not `redux.log`.
  - **Finding:** the happy emote 0x05 played and finished normally. The "freeze" was the **condition gesture 0x11
    (sleepy)** and its siblings 0x0E–0x13 (`updateConditionAnimation`). Since G3 they had been static placeholders
    (idle pose held under the template's timing), which looked frozen.
  - **Fix:** 0x0E–0x13 now retarget the template's own gestures. 0x0F, 0x10 and 0x13 are complex clips (in
    `retarget_complex_slots`); 0x13 loops forever (in `retarget_complex_loop_slots`). All species rebuilt: Veemon
    tolerance ×4; Gizamon, Crabmon and DemiDevimon gestures are weak (~0.27× template) but move.
  - The DW2-cheer change to Flamedramon's 0x05 stays; it looks better than the template's roar.
- **User: Flamedramon works** (sleepy gesture fixed).
- **Care/emote/training coverage for every new species.**
  - **Slot meanings, verified in code:**
    - `updateConditionAnimation`: 0x05 happy, 0x07 sad, 0x0E sick/injured, 0x0F hungry, 0x10 needs toilet,
      0x11 sleepy, 0x12 tired, 0x13 unhappy.
    - `tamerTickPraiseScold`: 0x0B praise ("pet"), 0x0C scold, 0x19 flagged scold.
    - `partnerTickFeedItem`: 0x08 eat, 0x0D refuse; 0x0B favourite food.
    - `partnerTickSleep`: 0x0B → 0x09 sleep.
    - Toilet: 0x0A.
    - Training: TRN offense plays `TRN_TRAINING_ANIM_IDS[template][0]` (a tech slot) and waits for frame `[1]`;
      TRN2 uses 0x0C, 0x12, 0x16, 0x1B, 0x25.
  - **Remaining placeholders replaced with template retargets:** 0x0A, 0x15–0x18, 0x1B, 0x1C. 0x17, 0x18 and 0x1C
    are complex forever-loops on some templates.
  - **Sizes:** all still fit; Veemon and Raidramon body tolerance is now ×5 (≈2.4° worst case).
  - **`species_anim_audit.py`** (`work/out/anim_audit.md`):
    - plays every care/emote/training slot per species and measures body motion against the template's slot;
    - **no slot frozen or missing; offense training reaches its trigger frame for all 17.**
    - "Weak" (<0.4×): Candlemon (idle, walks, moods, pet, scold), DemiDevimon (gestures, training 0x15–0x17),
      Gizamon and Crabmon gestures, Gomamon walks/sleep, and pet (0x0B, DW2 cheer) on Raidramon, Tapirmon and
      SaberLeomon.
    - "Strong" readings on idles (DW2 battle idle) and on 0x13: renders of Apemon and Gomamon 0x13 are intact.
- **User: DemiDevimon froze when hungry** (and likely tired and sleepy).
  - **Absolute motion matters, not the ratio to the template.** DW1's own condition gestures (0x0E–0x12) are mostly
    one shared droop loop moving 10–15 % of body height (Ogremon and Biyomon 4–6 %; Birdramon, Agumon, Tyrannomon
    and Devimon move more).
  - New species below 8 %: DemiDevimon and Crabmon 3 %, Gizamon 4 %, Kiwimon and Apemon 6 %, Candlemon 7 %;
    Veemon 7 % on 0x0E/0x12.
  - **Fix:** 35 test builds (7 species × donors Birdramon/Agumon/Garurumon/Devimon/Tyrannomon). Per slot, the donor
    with the most motion within 10–50 % went into `template_slot_donors_by_dw2`.
  - **Result:** all 0x0E–0x12 are now 12–56 % of height. Renders: DemiDevimon's wings droop when hungry, and its
    body nods when sleepy.
  - Test-build lesson: job lists written by Windows Python carry `
`, so strip them before `xargs`.
- **User: DemiDevimon's scold "freezes the sprite".** The anim log shows 0x0C playing frames 2–31 normally, so
  the stillness is visual. Patamon's scold tilts its **head** 62°; DemiDevimon's whole body is its head, and the
  special mapping moved it without tilting it.
  - **Fix:** `mapping_by_dw2` forces a mapping per species/slot. DemiDevimon 0x0C and 0x19 use `structural` (head
    tilt 62°, matching Patamon); renders show a flinch and a head-down sulk.
  - **Found everywhere with `fix_still_heads.py`:** the template head tilts >25° but ours <30 % of it. It tries
    five forced mappings per still slot, keeps the one nearest the template's tilt, and drops results >1.6× (flips).
    - Applied: eating 0x08 on 11 species (head now dips to the food); Gizamon happy/refuse; Candlemon sad/scold;
      Floramon sad; Apemon happy/sad; Dolphmon happy/sad.
    - Renders: Kiwimon pecks, SaberLeomon lowers its head, Candlemon slumps, Dolphmon curls.
    - The measures that exposed this: whole-body travel doesn't catch a still head (`species_anim_audit.py`),
      absolute motion catches tiny gestures, and head tilt vs the template catches a still head.
- **User: SaberLeomon's pet (0x0B) looked weird; its happy idle looks good.** The pet used the shared DW2 cheer (a
  battle crouch). It now uses Garurumon's own pet reaction (`slots_by_dw2`: template, `mapping_by_dw2`:
  structural): it rears up with its head raised, like Garurumon's. Plain mapping barely moved it.
  - Raidramon and Tapirmon also use the DW2 cheer for pet and were "weak" in the audit; switch them the same way
    if they look off.
- **User: hates the backflip in the pet reaction**, on Garurumon too. On SaberLeomon only the limbs spun a full
  lap while the torso stayed upright.
  - **Measured:** Garurumon 0x0B torso rotation peaks at 140° around ticks 33–48.
  - **Fix:** new moveset option **`cut_by_dw2`** ({dw2 id: {slot: frame}}). It keeps the clip up to that frame,
    eases back to the idle pose over 6 frames and holds it, and drops the template's root motion after the cut.
    SaberLeomon 0x0B is cut at 31: max bone rotation after frame 30 is now 30°. The render shows a dip, a proud
    head-raise, then idle.
  - Garurumon's own (original) pet still flips; changing it would mean editing the retail GARU.MMD.

## 17. Research: new techs from DW2 (2026-10-12)

- **DW1 tech capacity:**
  - `MOVE_DATA[122]` (power, MP, range, specialty, status, accuracy) and `MOVE_NAMES` (122 + NULL).
  - Tech ids in `DIGIMON_DATA.moves` are `uint8`.
  - **Learned techs are a 128-bit field** (`PartnerEntity.learnedMoves`; the save copies 0x10 bytes,
    `main_menu.c:3943/4007`), so **ids 122–127 are free without touching the save format**. More needs a save
    change.
- **DW1 tech effects** (`EFEDAT.EFE`, `btl/battle_effect.c`):
  - One 0x5000-byte block per tech, indexed by tech id (`getEFEDATEntry(id + 0x100)`); the file holds exactly 122.
    The loader accepts ids < 0x17A.
  - A block starts with 10 section offsets, then counts, then a script for an EFE bytecode VM (~450 `BTL_`
    functions) plus TIM/TMD resources.
  - The script also **applies the damage** (`BTL_checkCollision*`, `BTL_applyBoxAttackHit`), not only the visuals,
    and holds the per-type compatibility/anchor lists.
- **DW2 skills** (WAZADATA, file 0x25B; `src/main/skill.c`; parsed to `work/out/dw2_skills.json`):
  - **256 skills**, 0x44 bytes each: name, description, power (early ones 20–60), MP, cast anim (0–2),
    type (attack 190, others support/status), target, rank, specialty (DW2's 0–5, plus 6 = random), status and
    buff flags.
  - The visuals are `fxFiles`: up to 3 cast and 3 hit effects, each a **DW2 model + bone animation** (60 frames)
    spawned at caster/target offsets (`Stg30_SpawnSkillCastFx`). They are the same formats `dw2_model.py` /
    `dw1_anim.py` already convert.
- **Feasible paths:**
  1. **New DW1 techs with DW2 names and stats, cloned DW1 effects.** Clone a similar DW1 tech's EFE block (script,
     damage, visuals, compatibility list incl. the template types) into ids 122+, add `MOVE_DATA` and
     `MOVE_NAMES` rows, recolour the block's TIM palette to tell them apart, and put them in species' tech lists.
     Low risk, no new engine code.
  2. **Real DW2 visuals.** Convert the skill's effect models to TMD + animation and either
     (a) put them inside an EFE block and drive them from its script (needs the EFE object/render opcodes
     reverse-engineered), or (b) draw them from new C code beside a cloned script's damage logic.
     Bigger; (a) is the cleaner long-term route.
  3. **More than 6 new techs:** extend the learned-tech bits (save format change).

## 18. G6: new techs with DW2 effects (2026-10-12)

- **EFE block format** (verified in `btl/battle_effect.c`, `main/efe.c`; disassembler `tools/efe_disasm.py`):
  - **Header:** 13 words, then data at block + 0x34. Fields: startScript, initScript, uvAnims, uvAnimsEnd,
    subEffects, tmdStart, tmdEnd, timStart, timEnd, dataEnd, unk28 (3–11 in retail; not read by the loader),
    numSubEffects, effectId (= 0x100 + tech id; the loader rejects a mismatch).
  - **Kept in memory:** only block + 0x34 .. tmdEnd. The TIM is uploaded and then overwritten.
  - **Contexts:** the sub-effect contexts (28 B each) must end exactly at the TMD, because spawn searches
    contexts up to the TMD pointer. The loader zeroes 32 B of uvAnims per TMD object.
  - **Texture slot:** 256×32 at 4bpp and up to 6 CLUT rows. TMD CBA = 0x7A08 + 0x40·row. The loader adds the
    slot offset and replaces the TSB page bits, so blend mode (abr) bits are kept.
- **Script VM:** 18 opcodes plus 97 sub-ops. Variables are `l[x]` (current instance) or `g[x]` (block data).
  - `br` jumps when the comparison is TRUE (the compare helpers return 0 for true).
  - An instance is free when its `frame` is −1.
  - The engine increments `frame` and then runs `tick` for each context, then runs `draw` for each.
  - `ld.idx` reads `g16[table + 2·var]`.
- **Rotations (verified):**
  - `RotMatrixYXZ` = Ry·Rx·Rz (`matrixToEuler2` inverts it this way).
  - `drawTMDYXZ` draws with R·S at the instance's transform, so facing is `ry += caster facing`.
  - Positions turn with `EFERotateVector` (Ry for (0, f, 0)).
  - DW1 forward is −z, the same as DW2 model forward, so effect space = fighter space ÷ 5.11.
- **DW2 effects** (`fxmodel.c`, `fighter.c`; verified):
  - Each skill has up to 3 cast and 3 hit models, each with a 60-frame bone animation.
  - Bones are mostly flipbook frames: hidden (scale 0) except for a few frames.
  - The caster's animation is 50/60/70 for cast type 0/1/2.
  - Polygons are single-sided (nclip), with Gouraud lighting; semi-transparent ones mostly use abr 1 (additive).
  - DW2's effect frame rate is not fixed in code. **Inferred ~30 fps** (`RATE` 1.5 frames per DW1 tick); tune
    in playtest.
- **Converter** `tools/dw2_fx_efe.py` (spec `species/new_techs.json`):
  - Parts become TMD objects, one per visible bone, with unlit raw-texture prims `0x2F`/`0x27` (opaque
    `0x2D`/`0x25`).
  - Textures are islands per model + CLUT, box-filtered to 50 %, with palettes merged to ≤ 6 (median cut,
    STP kept, index 0 transparent), shelf-packed into 256×32.
  - Baked tables hold per-tick position, YXZ rotation and scale for the visible ticks only. Leading hidden
    ticks become a spawn delay.
  - **Script:**
    - **Controller:** faces the target until `fire_frame` (Spit Fire: 11), anchors at the template's tech
      bone, then spawns the carriers.
    - **Carriers:** caster, projectile (steers to the target, box hit `checkCollisionWithDefaultPower`, then
      spawns the hit parts) or target.
    - **Tracks:** each copies the carrier transform and draws one object.
- **Simulator** `tools/efe_sim.py`: a Python port of the VM plus a side-view renderer of the draw calls, which
  checks bytecode, transforms and texture packing without the emulator.
- **Game side** (`tools/g6_patch_sources.py`):
  - `MOVE_DATA[122+n]` rows and `MOVE_NAMES` entries (after the NULL of id 121).
  - `getEFEDATEntry` reads ids ≥ 122 from DW12.BIN (blocks follow the MMDs, 10 sectors each).
  - `drawMoveName` accepts the ids.
  - Evolution learns and equips (slot 2) any id ≥ 122 in the new form's list, so these are signature techs.
    Vanilla learning (brains table, evolution specialty ranges, battle `MOVE_LEARN_CHANCES[58]`) never offers
    them.
  - The species builder gives a new tech its DW2 cast animation.
- **DW2 texture animation** (`Gfx_AnimateModelTex`, `games/dw2 src/main/anim.c`; verified):
  - Most effect models copy an image rect and a CLUT row per frame (DR_MOVE) after a 0xFE marker in the model.
  - The file's destination area is only a placeholder. Demi Dart's "colourful circle" was that placeholder
    sampled as-is.
  - **Converter:** each flipbook group (entry, CLUT, image moves) becomes its own TMD object. Its frames are
    resolved (pixels + frame palette) and laid out in the atlas. DW1's EFE UV animation
    (`BTL_initializeUVAnim`, `BTL_tickEFEUVAnimation` → `BTL_offsetEFEPrimitiveUVs`; byte UVs, so deltas
    mod 256) moves the UVs to the next frame every tick.
  - **Animation phase:** UV animations run from load, so the flipbook phase is free-running, as in DW2.
  - Tall islands are stored turned 90° (the slot is 256×32).
- **Script size:** shared track routines (`trk_tick`, `trk_draw`); each instance holds its table base, length and
  TMD object (stride 0x44).
  - Tables are 9 global s16 arrays (pos, YXZ rotation, scale), and one instance per spawn site.
  - Hit modes:
    - **projectile:** box hit (`checkCollisionWithDefaultPower`);
    - **melee:** `applyLineAttackHit` from the anchor to the caster's feet during a window. Range 1 with
      distance 0 makes the battle AI walk up first (`battle_main.c:1350`, verified);
    - **target:** `addAttackObjectToTarget` at a tick.
  - Placements: caster, caster_ground (`setTransformToSourceBone(0)`), projectile, target (−height/2) and
    target_ground.
  - Melee anchors come from DW1 melee techs: bone 0 + forward offset (Sonic Jab, Megaton Punch).
- **Block budget (0x5000):** script + data + TMD + TIM (about 4.2 KB). Parts and bones are trimmed per tech in
  `new_techs.json` (`bones`, `merge_cluts`).
- **Models:** a new tech's slot shares the timing of a same-cast-animation twin in the list, so the two encode
  identically and are stored once. This keeps Veemon and Raidramon under `PARTNER_MODEL_BUFFER` (100,352 B).
- **Tools:**
  - `tools/dw2_fx_preview.py`: DW2's original parts, one row each, to decide where a part plays.
  - `tools/efe_sim.py`: plays a generated block, including UV animations, and prints the hits.
- **Tech chart page 2** (G6, `game_menu.c`; the Tech view grid is `MENU_STATE == 6`, verified; confirmed in game on g3_chart):
  - **Retail grid:** 7 specialty rows × 8 cells. The cell → id mapping was duplicated in `getEquippedSlot`,
    `equipMove` and `renderDigimonMovesSelected`, and the icons come from `renderDigimonMoveBox`.
  - **Page 2:** all of those go through `dw12TechAtCell(column, row)`. Page 2 is `DW12_TECH_GRID` (new techs
    in their specialty rows, −1 = empty cell). L1/R1 toggle `DW12_TECH_PAGE`, as on the evolution chart.
  - **Why it matters:** equipping is cell-based, so without page 2 an unequipped new tech could never be
    equipped again.
- **Status:** all six techs confirmed in game (2026-10-12, g3_tech): Demi Dart, Vee Headbutt, Fire Rocket,
  Blue Thunder, Marching Fishes and Howling Crusher. They hit, do damage and play their animation and effects.
  First-pass stats are in `new_techs.json`.

## 19. WarGreymon and a tech-data fix (2026-10-12)

- **WarGreymon** (type 198, DW2 0xD5, Ultimate from Greymon / Flamedramon):
  - Size 1.1× via the builder's new `--size` (species.json `size`): 597 tall.
  - Template MetalGreymon (12), used for the walk and all battle animations, tech timing and effect anchors.
  - Andromon (40) donates the run, emotes, care and training slots.
  - Tried and rejected: Leomon (ran "on ice"), Angemon (looked wrong) and Andromon alone (bad walk).
  - DW2 Digimon have no walk animation (only idle, cheer, hit/knockdown/get-up, casts, finisher, sleep), so walks
    always come from a DW1 donor.
  - **Stride fitting** (`retarget(fit_stride=...)`, opt-in per species via `fit_stride_by_dw2`):
    - The body moves at the template's speed, so a species with longer legs skates.
    - Leg-chain rotation changes are scaled down until foot travel matches the template's.
    - `tools/foot_slip.py` measures stride vs template. Opt-in, because applying it everywhere would change approved
      walks (DemiDevimon, Floramon, Kiwimon, Mushroomon, Tapirmon).
  - **Chart page 2:** medal-picture cells extended to the whole row (`chart_icons.py`), giving room for 28 new types.
- **Tech-data bug (fixed):**
  - `MOVE_DATA` has a JP-only row in an `#if VERSION_IS(JP)` block. The tools read both branches, so power / MP /
    range / specialty were shifted by one from tech 31 on. The game itself was always right.
  - Also, the extractor's EFE compatibility was a heuristic scan of the whole block: it was wrong for 98 of 122 techs
    (201 false types).
  - **Now:**
    - `dw1_evo_data.us_only()` resolves the conditionals (also used by `dw1_new_species.load_move_data`);
    - compatibility comes from the start script's `BTL_checkTechCompatibility` list (`efe_disasm.compat_list`);
    - both are checked against the retail executable (`MOVE_DATA` at SLUS_010.32 file offset 0x9623C).
  - **What it caught:**
    - Sonic Jab is a melee attack (52 power), but its list lacks Andromon's type. That is why it did no damage on the
      Andromon template.
    - Thunder Justice can't run on Garurumon's template, so it was removed from Raidramon and SaberLeomon.
- **Transitions:** plan for the G7 wipe in `work/TRANSITIONS_PLAN.md`.

## 20. G7: screen-change wipe and load profiling (2026-10-12)

- **Wipe** (`tools/g7_patch_sources.py`, walking exits = Tamer state 5):
  - A vertical line in the direction of travel covers the screen (8 ticks); the load runs under full cover; the line
    reveals the new screen (8 ticks).
  - The wipe object drives itself, like `renderFadeIn`: a map's head script can take the Tamer out of state 5
    (Green Gym does). The first version waited on the Tamer state and left the screen black.
  - No run-in: the Tamer stays at the warp spawn. An offset start can leave him on the exit tile if a script takes
    over.
  - `DW12_WIPE_ENABLED` (runtime, "dw12 transitions" window) switches back to the original fades.
  - Doors and script changes (`scriptTickChangeMap`) still fade.
- **Load profile** (`DW12_PROF` marks and the `DW12_READS` read log, shown by `redux_transition_log.lua`):
  - Each screen reads its `.MAP` (about 216 KB, ~1.0 s) and `.TFS` (493 KB, all real data, ~1.8–2.1 s).
  - The effect bank (an `ESALL.VHB` section, 0.8–1.2 s) and the music font (`FAALL.VHB`, ~0.3 s) are read only when
    the set changes; the game already skips identical ones.
  - Each NPC is a 9-sector texture slot from `ALLTIM.TIM` plus its `.MMD`. Those were 0.6–1.3 s per NPC, almost all
    of it seeks.
  - Finally `DG.SCN` (script, 0.3–0.4 s).
  - Measured in emulator VSyncs, which agree with 2× CD rates. The Lua host-frame count does not, so the absolute
    seconds there are approximate.
- **NPC models beside their textures:**
  - `DW12NPC.BIN` holds each type's texture slot followed by its model (196 types).
  - All `.MMD` file-table entries point into it; `loadDigimonTexture` reads `DW12_TEX_SECTOR`.
  - NPC loading dropped from 2.5 s to 0.6 s entering File City. The `.TFS` read got ~0.3 s slower, a longer seek back
    from the container at the disc end.
  - The whole load into File City went from 6.4 s to 5.3 s, and into Green Gym from 4.7 s to 4.3 s.
- **Linker gotcha:** this build drops `.sdata` from `file.c` (and probably other files). Initialized variables and
  string literals of 8 bytes or less vanish ("defined in discarded section `.sdata`"), so use arrays or longer
  literals.
- **Conclusion:**
  - On PS1 speed, a screen change is bounded by ~700 KB of background data at 300 KB/s.
  - Further options: per-screen bundles (one seek; disc size risk) or streaming the `.TFS`. Both are big or risky.
  - Instant transitions need a PC target.

## 21. Native PC port: feasibility (2026-10-13)

- **Decision:** port DW1 to PC ourselves from the decomp (plan and handoff: `work/NATIVE_PORT_PLAN.md`).
  - **Why not the maintainer's recompiled port:** its release zip is flagged (Defender `Trojan:Win32/Suschil!rfn`; the
    user reports 21/65 on VirusTotal) and it was re-uploaded under the same version. It recompiles the retail
    executable at retail addresses, so our modified game would not line up. It keeps emulated CD timing, so loading
    stays slow.
  - **Handling:** the zip was never extracted or run.
- **Findings** (`tools/native_syntax_check.py`, `tools/psyq_coverage.py`):
  - 85 of 106 DW1 C files compile as ordinary C under gcc; the rest fail only on the GTE inline-assembly intrinsics.
  - 1,506 of 1,668 64-bit pointer-cast warnings sit in the three effect-script engines.
  - Main plus 16 overlays have 5,689 global symbols with no duplicates.
  - DW1 uses 230 SDK names; 83 functions and 40 macros are missing from the DW2 port's SDK layer (the 3D model
    pipeline, `libgs`, is the largest part).
  - Hardware coupling is small: 32 fixed RAM addresses, no hardware registers.
- **Rules:** no third-party binaries run, no network code or updater in our port, read third-party source before
  adopting it.

## 22. G8: fifth egg (2026-10-14)

- **What:** the rebirth egg box (death of old age, script 212 section 0x47, routine 0x1D) offers five Digi-Eggs.
  - The fifth is the orange egg's stripes recoloured violet: the blue egg's ramp turned to hue 280.
  - It hatches `--baby5` (g3_build: 181 + the index of stem `DODO` in species.json, else Botamon, type 1).
  - With all lives lost, the game picks one of the five (`rand() % 5`).
- **Files** (`tools/dw1_tama.py` → `work/out/mods/g8/`):
  - `TAMA.TMD`: 30 objects (5 eggs × 6 parts). All eggs share one copy of the vertices and normals; the retail eggs'
    copies were byte-identical, which the tool checks.
    - 35,556 B of data, zero-padded to the retail 38,892 B, so the file table, the 19 sectors and the 38,920 B load
      buffer `DOO2_D_80071EE4` stay as they are.
    - The tool re-parses the result and asserts objects 0–23 equal the retail ones.
  - `TAMA.TIM`: CLUT rows 497 (egg model) and 498 (icon) filled. They were zero in retail.
  - Preview: `out/previews/g8_eggs.png`.
- **Sharing is safe:**
  - The PS1 `GsMapModelingData` (asm/us/main/psyq/libgs.s) adds the base to each object entry's vertex, normal and
    primitive offsets separately and never touches the data. Our native `libgs.c` does the same.
  - The flag bit stops a second pass, and the file is read fresh from disc each time.
- **Source changes** (`tools/g8_egg_patch_sources.py`):
  - `EGG_ICONS` gets 5 entries; it stays in main's `.sdata` (5 B).
  - New `.data` tables `DW12_EGG_ICON_V` / `DW12_EGG_ICON_CY` give each slot's icon v and palette row.
  - Icons sit at `i*36-72`; the box `MAIN_D_80134B90` is `{-102,-70,204,80}`; the cursor wraps `% 5`.
  - `REINCARNATE_BABY_TYPE[5]` (10 B) leaves `.sdata` for DOOA's `.data`, with the extern updated.
- **Sizes:**
  - `DOO2_REL.BIN` is 0xB714 (23 sectors, 236 B spare). It ends at 0x8007B714, below MURD at 0x8007C000; the 40
    new bytes overlap only overlays that already overlap DOO2.
  - `DOOA_REL.BIN` is 0x78C0 (16 sectors).
  - g3_build now tracks both overlays and stops if any tracked overlay needs more sectors than on the retail disc. It
    also checks that both TAMA files read back at their table sectors.
- **Verified** (native g8_test, hidden runs on a copy of the g3_wipe save; F1 menu "die of old age"):
  - The box shows five eggs (`out/previews/g8_egg_box*.png`), and the cursor wraps both ways.
  - Egg 5: the violet 3D egg breaks into violet shards and Botamon hatches (`g8_egg_5_*.png`).
  - Egg 1 still hatches Botamon (type 1) and egg 4 Yuramon (type 43).
  - VRAM (128, 488..503) matches the new TIM while the box is open and during the hatch: nothing overwrote rows 497
    and 498.
- **Not tested:**
  - On a PS1 emulator; the PS1 build only compiled and fits.
  - The lives == 0 random egg; it is code-checked only, and no test hook sets lives.
- **Native builds:**
  - Pass `--ps1-elf` (native_build picks the g3 ELF only for names starting with `g3`).
  - Copy the ELF first: `work/dw1/build/us_g3` is shared by every g3_build run.

## 23. G8: the fifth egg's line, Dodomon -> Dorimon (2026-10-14; first DemiMeramon)

- **Why:** the four In-Training carried all 18 Rookies (Tanemon 6/6, the table's limit; Koromon 5/6). The Rookie pick
  (`getInTrainingEvolutionTarget`) is only weight band (target weight ±5) × highest stat; every candidate gets the
  care and "came from" points. The new Rookies had the edge bands (0..9, 21..30) and every In-Training starts at
  weight 10, where the originals win the tie, so they needed dieting or overfeeding.
- **Design** (`work/species/g4_proposal.json`, approved by the user):
  - Purple egg -> **Dodomon** (type 199, Fresh) -> **DemiMeramon** (type 200, In-Training) -> **Candlemon** (highest MP or
    Brains), **Veemon** (Offense or Speed), **Gazimon** (HP or Defense). All three at weight 15, so the highest stat
    alone decides (outside 10..20 every candidate loses the weight point alike).
  - Koromon is back to Agumon / Gabumon. Gizamon and Crabmon (heavy band, 21..30) moved from Tanemon to Tsunomon:
    Tsunomon is the water line (light Gomamon / Tapirmon, middle Elecmon / Penguinmon, heavy Gizamon / Crabmon),
    Tanemon keeps Palmon, Betamon, Floramon, Mushroomon.
- **Models** (`tools/dw1_species_rigid.py`, one mesh on the 3-bone baby skeleton, the template's animations copied as
  they are; `build_species_batch.py` runs it for species.json entries without a `dw2` id):
  - Dodomon: the user's Digimon World Re:Digitize OBJ + 128x128 texture (`work/vendor/dodomon_redigitize/`, git-ignored).
    Turned 180 degrees about x (y down, facing -z: Agumon's head and DemiMeramon's tail show DW1 models face -z), scaled
    to Botamon's mesh width, set on Botamon's floor line, every triangle wound so that cross(v1-v0, v2-v0) · normal < 0
    (all of Botamon's, Agumon's and DemiMeramon's are). Texture: two 16-colour palettes chosen per triangle (80 of
    400 use the second: eyes, ears, chin); texels used by both keep 6 shared entries. Botamon's animations, hatch,
    tech 0x71 and data rows. 31 KB.
  - DemiMeramon: the enemy's own model and texture (type 127, `PUTI.MMD`, ALLTIM slot 127) with Poyomon's animations
    (Poyomon floats on the same bind pose: bone 1 at y -150), tech 0x73 and data rows; care data (RAISE_DATA) from
    Tsunomon (`raise_template`). Its idle animation's eye-strip texture copy is baked into the texture (the template's
    copies are dropped as for every species). C name `DEMIMERAMON_DW12` (g3_patch_sources adds `_DW12` when a retail
    name exists). 21 KB.
- **Code** (`tools/g8_line_patch_sources.py`): `getFreshEvolutionTarget` 199 -> 200; `initializeReincarnatedPartner`
  gives Dodomon Botamon's hatch stats; `animateEntityTexture` flickers type 200's flame like the enemy's (case 0x7f);
  Kunemon's bed (`handleSpecialEvolutions`) takes DemiMeramon like the other In-Training. G4 / chart tools: Fresh and
  In-Training rows (requirements unused, all -1); page 2 of the chart has no box for them yet.
- **Verified** (native g8_test, hidden runs from the g3_wipe save): the purple egg hatches type 199 with HP 90 / MP 110
  and lifetime 360 (`scratchpad` shots: egg, break, hatch jump, name prompt); the test menu's evolution check turns
  Dodomon into DemiMeramon (preview fixed: native_build gives `getFreshEvolutionTarget` a -1 default); DemiMeramon with
  MP / Offense / HP maxed evolves into Candlemon / Veemon / Gazimon; both render right in the field (Dodomon on the
  floor, DemiMeramon floating with its shadow). Not tested: a PS1 emulator; Dodomon's and DemiMeramon's emotes and
  care animations one by one (they are Botamon's and Poyomon's, unchanged).
- **Known:** Dodomon's ears poke through the egg while it breaks (cosmetic). Script checks that list the four
  In-Training (the tournament's "In-Training can't enter", script 213, and a few small-Digimon lists) do not know
  DemiMeramon or Dodomon.
- **Dorimon replaces DemiMeramon (2026-10-14, the user's call: DemiMeramon is a Fresh).**
  - DW1 has no unused In-Training: its only In-Training types are the four partners; no enemy or NPC type is labelled
    In-Training (Hagurumon and Tinmon have no level and only 3..4 animations). DW2 has none either.
  - Dorimon (type 200, stem DRMN): the user's `dorimon.glb` (a Sketchfab GLB: 8 rigid parts on bones, one 256 px PNG,
    a skin and an animation that are ignored) in `work/vendor/dorimon_glb/`. `dw1_species_rigid.py --glb` reads it with
    the node transforms applied (rest pose); `--yaw 180` turns it to face -z like the OBJ (this GLB faces the other
    way). Tsunomon's animations, data rows and tech 0x76; texture scaled to 128x128. 492 triangles, MMD 29 KB.
  - Palettes: palette 1 now starts with the palette-0 colours its own triangles use most (8, at the same indices) and
    gives its other entries to what palette 0 renders badly. Before, the body colour around Dorimon's eyes came out
    darker (a square around each eye); Dodomon's error also dropped (8.98 -> 7.35).
  - DemiMeramon is parked in `species.json` / `g4_proposal.json` "retired" (both ignored by the build); it still
    builds, and its flame case is added only while it is listed in "species".
  - Verified (native g8_test, then g3_wipe): Dodomon -> Dorimon by the evolution check, Dorimon -> Veemon / Candlemon /
    Gazimon with Offense / MP / HP highest (all evolved); Dorimon in the field.
  - `.gitignore` now also ignores model files (`*.glb *.gltf *.fbx *.usdz *.obj *.mtl`): the GLB in the repo root was
    not covered.

## 24. Evolution tree redesign (2026-10-14)

- **Aim check (`tools/evo_aim.py`):** for each Rookie / Champion and each target, the best odds a player can reach by
  choosing how to raise the partner (weight, care mistakes, discipline, happiness, battles, which stats to push),
  scored over nearby partners (weight ±3, stats ±15 %, an off-stat that grew anyway). It uses `g4_evo_sim.choose`
  (`calculateRequirementScore` + `get*EvolutionTarget` with the running-average quirk). `--vanilla` runs the retail
  tree. Inferred, not played: the odds are the simulation's.
- **Found:** with the right choices almost every path was reachable; 9 were impossible whatever the player does:
  - ours: Greymon / Flamedramon -> WarGreymon (the same six stats as MetalGreymon, which is listed first and wins every
    tie), Biyomon -> Kiwimon (Birdramon always has Biyomon's "came from" bonus), Mushroomon -> Kuwagamon (needs
    Kunemon's bonus);
  - retail, impossible in vanilla too: Agumon -> Monochromon, Biyomon -> Kabuterimon, Kunemon -> Kuwagamon and
    Vegiemon (list order + the running average), Ninjamon -> Mamemon (Piximon's requirements are the same).
- **Changes (user approved):**
  - The original Rookies are back to their own lists: Elecmon loses Raidramon and Apemon, Biyomon and Palmon lose
    Kiwimon, Penguinmon loses Dolphmon. The new Champions come from the new Rookies.
  - WarGreymon needs HP / Offense / Speed (no longer all six); Mushroomon drops Kuwagamon.
  - `g4_proposal.json` "order" (new in `g4_patch_sources.py`): Agumon, Kunemon and Biyomon's own targets reordered so
    every one can win; no requirement changed.
- **Result:** Rookie -> Champion 83 paths, all at 90 %+; Champion -> Ultimate 70, 68 at 90 %+, one impossible
  (Ninjamon -> Mamemon, left as in retail).
- **Verified in the game** (`--stat N:hp=..,offense=..`, a new test option that sets the partner's values, then the
  test menu's evolution check, which calls the game's own functions): Agumon -> Monochromon, Biyomon -> Kabuterimon,
  Kunemon -> Vegiemon (all three then evolved) and Greymon -> WarGreymon (the game's choice; the scene was not
  watched, a "Tamer level went up!!!" box from the setup evolution was in the way).

## 24b. WarGreymon runs with MetalGreymon's run (2026-10-15)

- The user found WarGreymon's run goofy. Its run slot (0x04) came from Andromon (`template_slot_donors_by_dw2` 0xd5);
  `foot_slip.py`: stride 133 against the template's 306 (0.43x), so it shuffled. Now MetalGreymon's run (the template):
  299 vs 306 (0.98x). Emotes, care and training stay Andromon's.
- The rebuild also: compresses the 9 tech animations less (tolerance x3 instead of x4: the smaller run left room) and
  drops two MetalGreymon texture copies from slot 0x1d, which the old builder had left in the record's tail where
  `strip_texmove_mmd` does not look (they would have pasted MetalGreymon's eye frames on WarGreymon).
- Not watched in game: automated runs kept hitting a "Tamer level went up!!!" box and a sleepy partner after the
  `--evolve` setup (the hook replays the evolution scene after that box).

## 25. One-screen evolution chart (2026-10-14)

- **Replaces** the retail chart page and G5's page 2 (`tools/g5_patch_sources.py`, `tools/chart_icons.py`; research
  in the session: `EVO_CHART_BOXES` positions are screen pixels, icons are drawn at pos - (160, 120)).
- **Layout** (`chart_icons.py`, from the tree via `evo_aim.tree`): level columns Fresh 1, In-Training 1, Rookie 3,
  Champion 5, Ultimate 3 at a 20 px pitch (18 px boxes) in five frames in the retail colours, 7 rows. Each egg line
  gets its own Rookie rows with its Fresh and In-Training on the first; a Rookie of no line (Kunemon) takes a free slot;
  Champions and Ultimates are sorted by their parents' rows. 82 Digimon: the 61 retail icons from SBOY.TIM (types 1..61),
  21 new ones in 12 free cells and 9 medal cells. Preview: `work/out/previews/chart.png`.
- **Icon fix:** `fit()` skipped no palette, and SBOY palette 15 has white at index 0, so Raidramon, Apemon, Triceramon
  and SaberLeomon showed a white square; palettes whose index 0 is not 0x0000 (and the all-zero 7) are no longer used.
- **Selecting** (Cross on the tab) starts on the partner; the cursor moves to the nearest box in the pressed direction.
  Lines from the selection's parents (blue) and to its evolutions (yellow) come from the `to` lists of every type
  (complete; the `from` lists keep only 5), drawn under the icons; the other icons are dimmed (`renderRectPolyFT4`
  flag 1); the name of a raised selection shows bottom left (written into the chart's text area at v 0x30, as the
  detail view does). Cross opens the retail detail view as before.
- **MWCC:** `EvolutionPath.to` is `uint8_t` since G1, and reading it through an `int8_t *` stops the build with only
  "string 10000:145 not found".
- **Verified** (native g8_test, then g3_wipe; hidden runs, raised flags set with `--trigger`): overview, selecting from
  the partner, focus lines and dimming, name, cursor moves, detail view open and close, leaving the menu.
- **Hand-drawn icons (2026-10-15):** the user's icon sheet (a 921x679 screenshot of 16x16 icons at about 3x, 16 x 12
  cells, origin unknown; `work/vendor/chart_icons/sheet.png`, git-ignored) replaces the rendered icon where
  `work/species/chart_icons.json` names a cell: WarGreymon 5,12, Veedramon 1,9, Candlemon 0,11, Floramon 2,5,
  DemiDevimon 1,5, Dodomon 0,0, and, less certain, Gomamon 7,5 and Mushroomon 0,13 (matched by eye, helped by a hue
  comparison with renders of our models; the others are not recognisably in the sheet).
  - `chart_icons.py` samples each cell at its pixel centres (`tim.read_png`, stdlib), the sheet's bluish background
    (6, 7, 13) becomes transparent (the reddish near-black outlines stay), and each icon gets its own 15 colours.
  - Those palettes go to SBOY CLUT rows 16.. = VRAM (112, 504..511), which no Digimon model uses (model CLUT columns
    end at row 503); `dw12ChartIcons` saves the rows and loads the palettes while the chart tab is open, and puts them
    back when it closes. Verified in game: the icons in their colours; the field after closing the menu unchanged.
  - Up to 16 palettes: n = 0..7 at (112, 504 + n), 8..15 at (128, 504 + n - 8) (`dw12ChartClut(k)`, k = 16 + n; one
    32x8 block saved and loaded). VRAM dumps in the field (screen 28) and with the chart open: rows 504..511 hold data
    only at x/16 = 14, 16, 20..23, 32..35, 44..45, 52..60, so x 112..143 is free there (not checked on every screen;
    the save/restore covers it).
  - Bigger sprites (`{file, background, crop?, dark?}` entries): `shrink_sprite` votes per 16x16 block (mostly
    background -> transparent, mostly outline-dark -> black, else the most common colour). Raidramon (60x50 at 3x):
    head and chest only (the whole body is a smudge at 16 px); Flamedramon (about 45x49 at 9.5x, noisy): whole.
    Best input: 16x16 PNG at 1x, 15 colours or fewer, plain or transparent background, dark outline.
  - Then (same day) the user's 32x32 sprites (at 8x on white) replaced Raidramon's crop and WarGreymon's sheet icon and gave
    SaberLeomon one: 11 hand icons (WarGreymon, Veedramon, Candlemon, Floramon, DemiDevimon, Dodomon, Gomamon,
    Mushroomon, Raidramon, Flamedramon, SaberLeomon). `tools/chart_labelled.py` draws the chart with names
    (`work/out/previews/chart_labelled.png`).
  - The user found the shrunk 32x32 Raidramon / SaberLeomon / WarGreymon icons poor: WarGreymon is back on the sheet
    icon (5,12); SaberLeomon uses `tools/icon_pixel16.py` (the 32x32 sprite's exact pixels, 8 flat colours, a 2x2
    vote that keeps dark lines, a silhouette outline); Raidramon is hand-pixelled (16x16 drawn from the big sprite:
    dark body, yellow horn, blue spikes, red eye and chest, white claws). Both are `native` entries
    (`work/vendor/chart_icons/*16.png`, 16x16 on magenta).
  - Colour bug (fixed): `median_cut` split boxes at the median of their pixels, so a colour covering most of an icon
    (Raidramon's black) took every split: 6 black slots, its yellow came out orange and its blue grey. Now an icon with
    15 colours or fewer keeps them exactly, and bigger sets are split at the median of their distinct colours.
    Raidramon: the user preferred the first hand-pixelled version with the outline closed at the top (6 pixels at the
    horn's left and above the blue spikes) over a redrawn one with a generated outline.

## 26. Test-menu evolutions left the map dark (2026-10-15)

- Symptom: after evolving into WarGreymon from the test menu, the map showed dark blocks (some background tiles
  stayed faded); in hidden `--evolve` runs the map stayed black and the scene played twice. Same in the vanilla exe.
- Cause (verified in the code): the game starts every evolution with `tamerSetState(6)` (the Tamer stands still) and
  then `partnerSetState(13)` (item.c `handleEvoItems`, evolution.c). Our test menu (`Dev_EvolveInto`) and the
  `--evolve` hook only did the second, so the Tamer kept walking and taking buttons during the scene. In the runs the
  map never came back after the first scene (noise, then black) and a second scene started. Inferred, not traced: the
  scene fades the map palettes (evl.c state 0) and the Tamer's free state interferes with putting them back.
- Fix: both call `tamerSetState(6)` first. Checked: one scene, the map comes back, clean while walking across the map.
- Not a WarGreymon problem and not in the mod's disc data; real evolutions (care, items) already did this.

## 27. G9: groundwork for new screens (2026-10-15)

### 27.1 What a screen is [V, from the decomp]

- **Screen table**: `MAP_ENTRIES[255]` (map.c): file name, 8-bit and 4-bit image counts, flags (`& 0x1f` music/sound
  set, `0x40` indoor = no day/night, `0x80` the file's NPC data is read), doors id, toilet id, loading-name index into
  `MAP_NAME_PTR[70]`. Screen ids are one byte everywhere (`CURRENT_SCREEN`, saves, exits). Free rows (no file):
  **239–246, 250–252** (11). File names are unique on the disc; the game finds every map file by name only
  (`lookupFileTable` takes what follows the last `\`), so the `MAP/MAPn` folder does not matter.
- **.MAP** (`loadMap`): a header of section offsets, then the sections:
  - setup (`loadMapSetup`): camera `GsRVIEW2` stored halved, 3 lights, ambient, projection distance, the two
    favourite-area lists (the partner's mood on this screen), the background grid (width, height, one word per 128 px
    tile, -1 = none);
  - 8-bit then 4-bit TIM images (overlay pieces);
  - objects (only when there are images): sprite definitions (texture rect, depth, palette, transparency) and
    animated instances (8 frames, 8 times, screen position);
  - entities: 10 exits (arrival point x y z + facing, target screen, target exit), then the NPC Digimon (type, place,
    stats, moves, AI sections, up to 8 waypoints);
  - collision: 100 x 100 bytes, one per 100 x 100 world square, cell (50, 50) at the origin, the ground at y = 0.
    Values in the retail maps: 0 walkable, 0x80 blocked, 51–73 step-on event (script section = value), 81–86 press X
    (section = value), 110–116 exit (exit = value - 110), 120 toilet.
    Walls are tested at an entity's leading edge (its centre ± `DIGIMON_DATA.radius`, the Tamer about 120 units:
    `checkMapCollisionX/Z`, any value with bit 0x80), triggers at its centre (`getTileTrigger`): an exit or
    step-on strip needs walkable (or trigger) cells about 2 cells deep behind it, or the edge stops the Tamer
    before his centre reaches it (the first G9 test exit, painted on the last row before a wall, did exactly that).
- **.TFS** (`setupMap`): a word, the palette count (1–3: day, dusk, night), 256 colours each, then per grid cell
  that is not -1 a word and 128 x 128 8-bit texels.
- **Camera / background** [V by drawing]: the background sits centred on the camera axis (`cameraX +
  DRAWING_OFFSET_X` stays `width / 2`), so a world point lands at background pixel (W/2 + h x/z, H/2 + h y/z) in view
  space (`GsSetRefView2`). `map_view.py` draws the collision grid that way; on screen 28 and the Green Gym the
  walkable cells cover exactly the floor in the picture.
- **Scripts**: arriving on a screen runs section *screen id* of the map head script (MAPHEAD.SCN = script 0,
  `runMapHeadScript`). Its `SET_SCRIPT script screen` loads the map file and picks the event script (DG.SCN); then
  music, NPCs (`LOAD_DIGIMON` / `SET_DIGIMON type slot autotalk`), conditions. When the head section ends the game
  uploads the background and runs the event script's section 0xFE (arrival scene) if there is one. Event sections:
  NPC talk = the NPC's `script` value (its speaker number for `SET_DIALOG_OWNER`), step-on / press-X = the collision
  value. DG.SCN: an offset table in its first 2048 bytes (222 scripts used, room for about 510), scripts at sector
  boundaries, read in whole sectors into `MAP_SCRIPT_BUFFER` (0x4000 in the US build). It is the one file the game
  finds through the ISO directory (`readFileSection` → `CdSearchFile`), not the file table.
- **US text** [V]: full-width Shift-JIS, 2 bytes a character, `0D 00` new line, `0D 00 00 00` end. The US font
  (font.c, US block) has 79 glyphs: letters, digits, space, `! + , - : ; = ? \`, `。` for `.`, `「 」` for `'`, ○ □
  △ ×. Lines in the retail text are at most 30 characters.

### 27.2 Tools

- `dw1_map.py`: a screen's .MAP + .TFS ↔ a folder: `screen.json` (everything above, plus the MAP_ENTRIES row when
  decoded by screen id), `background.png` (indexed, exact texel values, palette 0 for viewing), `collision.png`
  (100 x 100 grey, exact values), `images/*.tim`. `check`: all 242 retail maps decode, write, read back and encode
  **byte for byte** (and a changed exit or collision cell does change the output). Stdlib only (`png8.py`).
- `map_view.py`: the background with collision colours, exit labels (`exit 1 -> 29:0`), arrival points and facing,
  step-on / press-X numbers, NPCs with their talk section and paths.
- `map_paint.py`: the collision as an indexed layer the size of the background (palette index = collision value,
  each cell drawn where the camera sees it); paint it over the picture in an image editor and import it: every cell
  whose centre is in the picture takes the value there. Export + import without edits changes 0 cells (screen 28:
  5339 visible cells, Green Gym: 3332).
- `dw1_script_asm.py`: assembles event scripts from a small text language (sections, `@labels`, typed ops, `IF
  pstat[..] / trigger(..) / raw(..) ... else @label`, `SELECT @a @b "A|B"`, `SWITCH`, `TEXT "..|.."` in US text,
  `BYTES` for anything else; `#lift` / `#sub` copy and rewrite a retail section). `dw1_script_lift.py` writes the
  same language from retail scripts: **all 222 (MAPHEAD.SCN + DG.SCN 1-221) lift and assemble back byte for byte**
  (23,709 typed lines, 11,514 BYTES lines for ops without a schema yet). Facts it settled [V]:
  - IF joins (`scriptIfInstruction`): 0x80 = and, 0x40 = or, neither = the result restarts from this condition.
    The old disassembler printed "or" for "neither"; fixed.
  - A menu (`SELECT`, op 0x10) is the op, the count, one jump per line, then a plain text block; it ends there (script
    6's first choice starts right after its text). The `12 00` after some menus is unreachable leftover bytes.
  - Section tables can name a section twice (scripts 4, 52, 102: only the first counts) or point into the middle of a
    text (4 scripts: 102, 168, 209, 213, odd offset 0x1615): `section N again` / `section N = 0x1615` keep them.
- `g9_maps.py` + `g9_patch_sources.py` (+ `g3_build.py --maps <registry>`): a registry (`work/maps/*.json`) lists new
  screens (free row, file name, map folder, script, a new loading name or an existing one) and links (an exit of a
  retail screen, its cells and arrival point). The build encodes the screens, assembles their scripts after the
  retail ones in a copy of DG.SCN, rebuilds linked retail screens, packs it all at the end of `DW12.BIN` (a container
  of its own would be a new root entry: the root directory outgrows its sector and the whole disc shifts; the first
  test build did exactly that, 614 table problems) and patches the
  code: the MAP_ENTRIES rows, new loading names, file table rows (new files; DG.SCN and linked maps moved into the
  container), `readFileSection` through the file table, and `runMapHeadScript` sending a new screen to section 0x100
  of its own script (so MAPHEAD.SCN stays as it is: its buffer has 314 bytes to spare).

### 27.3 First new screen in the game (test disc `g9_test`, native exe `work/native/build/g9_test`)

`work/maps/test_screen.json`: screen 239 = `DW12T01`, a copy of screen 28 with a bluer palette (`dw1_map.py decode
28`, palettes edited in screen.json), script 222 (`work/maps/DW12T01.dws`), new loading name "New Cave"; screen 28's
exit 2 leads there. Disc check: 0 problems; the 4 files read back at their table sectors. Hidden native runs from the
user's save (verified on screenshots and position logs):
- `--warp ...:239:0`: the new screen loads at its arrival point, blue cave, "New Cave" drops down.
- Sign (press X on cells 81): "This is a new screen. / Made with the G9 map tools."
- NPC: the head section's `LOAD_DIGIMON` / `SET_DIGIMON` put Drimogemon in the corridor; talking to it shows
  "Drimogemon / Welcome to the new cave!".
- Exit 0 of the new screen (the left tunnel) leads back to screen 28's new arrival point.
- Screen 28's new exit: the game sees trigger 112 there; the first cells (rows 62-63) could not be reached (see the wall
  rule in 27.1), moved to rows 61-62: walking down to the fence now sweeps into the new screen ("New Cave").
- Rebuilding with only map data changed leaves the code patch identical (same sectors): the native exe need not
  be rebuilt.

### 27.4 File City south: a new area from the town's own art (2026-10-16)

The user's route: Jijimon's house (218) → File City main (TWNA01-13, 204/168-179) → down into the market (TWNB01-24,
180-203) → down again into the new area.
- **The market has 24 versions** (which shops are built). The upper town's step-on 51 (script 162 section 0x33) picks
  one by triggers and `WARP_TO`s its exit 1 (the top). All 24 share one camera (pitch -37°, yaw 0) and the empty
  first version (180) shares its palettes with 181-182; 184-203 have another palette set.
- **Rotation** [V from retail arrivals]: 0 faces down the screen (-z), 1024 left, 2048 up, 3072 right; the partner
  starts 200 units behind the Tamer (`loadMapEntities`). TWNB01 exit 1 (arrival at the top) is 0, TWNA13 exit 0
  (arrival at the bottom) 2048.
- `map_kitbash.py` builds a screen from a recipe (`work/maps/fc_south.json`): a base screen (camera, palettes, size)
  optionally mirrored (a yaw-0 camera sees a mirrored world, so the picture stays right), pieces pasted from screens
  with the same palettes (`classes`: only some colours, e.g. trees and grass, so a piece keeps its natural outline;
  `poly`: an outline in the new picture; `feather`: a dithered edge), walls / floor / triggers / arrivals in picture
  coordinates. Collision is carried over: each cell takes the cell of the source pixel under its centre (ground point
  through the source's camera). Colour classes come from palette 0 (greys = paving, tans = dirt and the circuit
  lines, light greens = grass, dark greens = trees).
- **File City south (screen 239, `FCSOUTH`)**: the empty market mirrored; its two side paths grown over with its own
  tree edges, a tree line and hedge along the bottom; no overlays (30 retail screens have none), no NPCs. The path at
  the top is step-on 51; its section is script 162's 0x33 lifted, the Tamer walking north instead of south and every
  warp going to exit 7. Every market version gets exit 7: the 2 nearest walkable rows under the bottom middle (28
  cells each), arrival a little above, facing up.
- Camera math (`camera`, `ground_point`, cells) moved to `dw1_map.py` (stdlib): the disc build uses it without PIL.
- Test disc `g9_test` (`g3_build.py g9_test --evo-item-test --maps work/maps/file_city_south.json`): 0 table
  problems, 27 files read back. Hidden native runs from the user's save (screenshots and position logs):
  warp to the market's top (180:1) → walking down to its bottom middle changes to screen 239 at the new arrival
  point; stepping on the top path walks the Tamer north and warps to market version 181 (the one this save's
  triggers pick) at its bottom; at midday the plaza scrolls over its whole area, the tree walls hold on all sides,
  "File City" drops down on arrival; at night the area takes the night palette like the market.
- `--seek-tile` (testhooks.c) now takes several walks in a row (it kept only the last one).
- Not done: the new area's background has no AI-upscaled HD tiles in the native pack (the market's own tiles
  still match theirs: only their .MAP changed).

### 27.5 The meadow, the closed right side, Jijimon's move (2026-10-16)

The user asked for: no grey circuit floor (or at least no circle), the right side closed "like before Kunemon eats
through it", and Jijimon living in the new area after the final boss, talking about expanding the city.
- **"Before Kunemon"** [V]: the market's right path (to Digimon Bridge) is closed until Kunemon joins the city
  (trigger 232, set in script 2: "Come to the city and work off what you ate!"). The market's arrival section (script
  163 0xFE) then hides overlays 0x18 / 0x19 (24 x 64 bushes at (744, 160), map palette) with `SET_OBJ_VISIBILITY obj
  1` and otherwise makes the path's cells impassable. `renderMapOverlays` skips an instance whose flag is 1. The
  right step-on (163 section 0x35) does nothing without trigger 232.
- **Meadow floor**: `map_kitbash.py` `fill` re-floors the plaza with the lawn of the empty main town (TWNA01, screen
  204, rect (60, 430, 560, 115)). Each target pixel's ground point (this camera) is moved by a patch offset and seen
  through TWNA01's camera, so the grass keeps the right perspective; 48-pixel patches overlap by a quarter and pick
  of 24 random offsets the one that best continues the overlap; overlaps are dithered. Colours: each TWNA01 index goes
  to the TWNB index closest over day, dusk and night together (mean 6 RGB steps per channel, `remap_table`). Floor
  mask: mid-grey pixels ("paving"; dark greys are tree shade) in regions of 2000+ pixels (the sewer covers' grey
  middles stay), closed by 3 pixels (the circuit lines), grown 2 pixels into anything but trees; laid before the tree
  pastes so their dithered edges fall on lawn. A second small fill takes the manhole's dark ring.
- **Right side**: a ragged patch of the market's own trees (dithered edge) from the top-right trees down to the tree
  wall; the bush overlay itself was tried and looked like a pasted rectangle here (its lit side was made for the
  market's path). Walls: `block_classes` (a cell is blocked when 60 % of the pixels around its centre are dark foliage)
  plus two rectangles (right edge, the hedge's lit bottom middle). No walkable cell within 40 px of the bottom or
  20 px of the sides.
- **Jijimon** (type 117, NPC record copied from his house, slot 0, talk section 5): the meadow's head loads him once
  trigger 50 is set (`TRIGGER_BEATEN_GAME_ONCE`, set in script 184 after "Peace has returned to File Island"). His
  talk is his house's section 5 lifted as it is (the post-game story still starts there: Analogman's return,
  Machinedramon, the Chained Melon); where it would go on to his usual talk (JUMP_TO_FILE 210 51: hints, the Mt.
  Infinity news), the meadow first gives the city speech once (trigger 770; it was 500, which is NOT free: 384-511
  are the shops' stock bits, see §30.6) and a short line after that.
- **His house** (screen 218) is taken over (`overrides` in the registry): its map head comes from mod script 223,
  which leaves him out after trigger 50 and names itself as the house's event script: a relocatable lift of script
  178 (`#lift-script`) with two edits, the save machine's first explanation (0x55) and "You woke up..." (0x14) skip
  Jijimon once he has moved (those are the only house sections that use entity 5 besides his talk).
- **Test menu (F1)**: World page "Game beaten" switch (trigger 50, on test saves: e.g. Jijimon in the meadow);
  page 5 "Warp": places (one per area name, File City through Jijimon's house so the game picks the town's stage,
  then screens the mod adds), then every screen with a map file; Enter warps when the menu closes (`Game_Warp`).
  The list is generated per build (`native_build.py gen_warps` → `gen/warps_gen.c`) from the build's own map.c
  and map.yaml, each screen's arrival exit from the retail disc's .MAP (the first exit with an arrival point).
  Found on the way: a comment inside a MAP_ENTRIES row breaks the row regex every tool uses (only the generated
  build source has one: the generator strips comments); YAKA01 and YAKA21 are retail rows without map files.
- The native build now takes `work/out/<disc>/SLUS_010.32.elf` (g3_build.py keeps it) before the shared
  `work/dw1/build/us_g3` one, which holds the last disc built; g3_wipe has no copy until its next rebuild.
- Tools: the lifter writes every jump with a label (also into section starts), `lift(..., relocatable=True)` (218 of
  222 scripts), `#lift-script`, `#sub` on the whole block (multi-line), `then` jumps in IF; g9 `overrides` and a
  redirect table over all redirected screens.

### 27.6 Triceramon's shop job (2026-10-16; test disc `g9_test`)

The user asked for a shop job like Monochromon's, run by Triceramon, paying Brains +30 and MP +300 on top, once a
day (his recruitment comes later); and for buildings from around the game rather than File City's own houses.
- **The building** [V in game]: the workshop shed by the broken bridge (MAYO08A, screen 9: camera pitch 43° and
  0.139 px per unit against the meadow's 37° and 0.138; the only free-standing building on grass with a matching
  camera besides File City's). In the meadow's top-right corner, its roof cut by the picture's top edge as in its
  own screen, cut out along an outline (shed, concrete, bottles, barrel, pipes), dithered 4 px. A colour-class
  filter was tried first and let the meadow show through rusty and greenish parts of the walls.
  - Other art sets: `map_kitbash.py` `imports` (laid last). The meadow picture uses 207 of 256 palette indices; the
    other 49 take, one by one, the shed's colour with the most pixels x error left, with its own dusk and night
    variants; every other colour maps to the closest over all three palettes (`import_colours`). The colours came
    through almost unchanged, at night too. Pixels of colour 0 (see-through: black behind the picture) become the
    darkest solid colour (the porthole showed grass otherwise).
  - Candidates looked at: all 242 screens (contact sheets); File City's houses ruled out by the user; Gear Savanna's
    stall (pitch 21°) and the cuckoo house (built into its rock) did not fit.
  - The user's Tamers University model (GLB) was rendered into the meadow by the new `glb_render.py` (the screen's
    own camera, z-buffered, supersampled, numpy) and then dropped at the user's call; the tool stays for later scenes.
- **The shop** (screen 240, TRISHOP): a g9 `copy` of GCAN11 (screen 49) with exit 0 to the meadow's arrival 1 and
  NPC slot 0 as Triceramon (type 191, built on Monochromon: his counter animation 0x1C works). Loading name 70
  "Triceramon's Shop". Customers' NPC records (slots 1-4) as in the original.
- **Script** (`work/maps/TRISHOP.dws`): the map head loads Triceramon once trigger 501 is set; script 49 lifted
  whole with edits by shape: the counter (press-X 81) is shut without him, his own welcome the first time (502),
  "Come back tomorrow" after a shift the same day (503 and pstat 0xD0 == 0), else Monochromon's "Do you want to
  work?" and his job as it is (half-way flag 101 -> 504). Pay as his (500 / 1500 / 2000 Bits by pstat 0xF3), each
  plus `ADD_STAT` (op 0x35, clamped by `enforceStatsLimits`) Brains +30, Max MP +300, MP +300; the best result
  thanks you instead of Monochromon joining the city (no trigger 247, no pstat 1). After the eight hours
  (`ADVANCE_TO_DATE`) pstat 0xD0 = 0, so a shift that ends past midnight does not count as the next day; then
  `WARP_TO` the meadow's exit 1, in front of the shed.
- **Customers**: scripts 199-202 hand back with `JUMP_TO_FILE 49 82`; g9 `scripts` builds copies (TRICUST1-4, ids
  225-228) that hand back to TRISHOP. `$ID_<name>` gives any mod script's id in any .dws.
- **Once a day** [V, clock.c / script_common.c]: `dailyPStatTrigger` (midnight, also from `advanceToTime` and
  `SET_DATE`) counts pstats 0x1C-0x1F up (stuck at 0xFF); the registry's `daily_pstats` adds 0xD0 there
  (`g9_patch_sources.py`).
- **The door** (step-on 52, meadow section 52): with trigger 501 it warps to the shop's exit 0; without, "The
  workshop is locked." and the Tamer is walked a step back (a step-on fires every frame he stands on it, tamer.c).
- **Test menu**: World page "Triceramon joined" (trigger 501).
- **Verified** (hidden native runs on the user's save, g9_test): door locked without 501; with it, into the shop;
  Triceramon at the counter, his welcome, the job, customers; one shift (sales counter set to 19 to shorten it):
  Brains 183 -> 213, MP 1098 -> 1398, Bits 2200 -> 2700, the clock 04:18 -> 12:18, back in front of the shed; the
  same day "Come back tomorrow"; the next day (clock set to 08:00) the job starts again.
- Script ids now: 222 FCSOUTH, 223 TRISHOP, 224 Jijimon's house (override), 225-228 the customers.

## 28. English rewrite (2026-10-16)

The user asked to fix the game's infamously bad English. Style guide: `work/TEXT_STYLE.md`. All extracted and
rewritten text is game content and stays in `work/out/text` (ignored by git).

### 28.1 Where the text is and its limits [V]

- **Dialogue**: event scripts, MAPHEAD.SCN (script 0) and DG.SCN 1-221: 4,612 boxes (TEXT) and menus (SELECT) in 212
  scripts, about 158,000 characters. Built-in text: the decomp's `text/*.yaml` (en_us), 533 rewritable strings.
- **US font** (font.c, US block): 79 glyphs, proportional (`GlyphData.width`): capitals and `+ - =` 12 px, most
  lowercase and digits 8, `f j` 6, `i l` 4, space 4, `. , ! ' : ;` 5. A code without a glyph draws the table's last
  glyph. Built-in ASCII goes through `convertAsciiToJis` (with `.` and `'` special-cased in `drawString`): the same set.
- **Text box** (`setupDialogueBox`): 262 x 59 px, `registerTextbox(0, 0, 4, ...)`: 4 rows, the first holds the
  speaker's name unless the owner is 0xFF. `drawGlyph` skips glyphs starting past x 244. `showTextbox` writes each line
  into a 64-byte row (32 two-byte units incl. colour codes and the line end). Retail lines reach 229 px. Limit used:
  232 px and 31 units; lines per box 3 (4 for the narrator), never fewer than retail had; sections that size or place
  their own box (`SET_TEXTBOX_SIZE` / `_MODE` / `_ORIGIN`) keep line counts and widths.
- **Sizes**: DG scripts read into `MAP_SCRIPT_BUFFER` (0x4000 in the US build; the largest retail script is 0x3800);
  MAPHEAD.SCN is read whole (sector by sector) into a 0x61A8 buffer (retail file 0x606E: 314 bytes to grow; the
  sectors' tail spills into the offset table, which is read after it). Overlays have 120-1,700 bytes free each
  (`g3_build.py` refuses one that grows past its sectors).
- **Item descriptions** (US): one line drawn at (0, 0xB4) in a 252-px area. **Jukebox**: `calculateMusicMenuStrings`
  pads names to 12 two-byte units; names over 24 bytes underflow `padWithSpaces` (the crash of §26's crash test), so
  the rewrite keeps every track name at most 24 characters.

### 28.2 Tools

- `dw1_text.py extract work/out/text`: `boxes.json` (id `script:n`, speaker, kind, limits), readable script copies with
  ids (`scripts/NNN.txt`), 8 batches. `check` validates rewrites (font, width, lines, page splits, control units in
  order, each script's size after the rewrite). `build` / `apply_script`: lift (labels), swap the text (a box may
  become several boxes), assemble. Round trip checked: one box split in two, the rest of script 178 structurally
  identical.
- `dw1_ytext.py`: the same for the built-in strings (limit: the widest original of the same file and block); `patch`
  rewrites `en_us` values in a decomp tree in place (byte-exact elsewhere, line ends kept).
- Build: `g3_build.py ... --text work/out/text` → `g9_maps.py --text work/out/text/fixed` applies the rewrite to the
  retail scripts first (so `#lift` copies get the new English), lays DG.SCN out anew (all scripts, sector-aligned,
  table rewritten; unused table entries keep their bytes) and moves a rewritten MAPHEAD.SCN into the container; and
  `dw1_ytext.py patch` rewrites the built-in text before the build. The two Jijimon scripts' `#sub` edits match by
  shape, not by English or offsets.
- The rewrite itself: 8 parallel helpers on the dialogue batches, one on the built-in strings, all with the style
  guide, the name list (`work/out/text/glossary.txt`: Digimon, techniques, items, places, cups) and the checkers.
- **Jump tables** [V]: some sections are tables the C code indexes, not code: `resolveMapHeadEntry(section, idx)`
  (script 0: shop, jukebox, keeper and other lines; `showMapHeadTextbox`, `showMapheadSelection`) reads the word at
  `section + 4 idx + 2` and shows the TEXT there; `getCupDataJumpTableEntry` (tournament.c) does the same in the
  current event script for the arena's cup records. Each entry is a `JUMP_TO` (16 00 lo hi). The lifter decoded only a
  section's first JUMP_TO, so the other entries stayed raw bytes with fixed offsets: moving text would have sent the
  shops to the wrong lines. `dw1_script_lift.decode` now decodes runs of JUMP_TOs (`JUMP_TABLES`): all 222 scripts
  still round-trip; script 0 has 17 table sections, 998 entries, all still pointing at the right box after its
  rewrite (checked by following every entry). Table targets are never split into pages.
- **Scripts that cannot move** (102, 168, 209, 213: `data_tables`): their cup tables lead to records of pointers into
  texts and trigger lists (`dget.c` reads section 0xB as a trigger list), some at odd offsets. They are lifted without
  tables and rewritten in place: each box at most its retail byte length, padded with invisible trailing spaces (and
  empty lines while the box has lines to spare). Checked: same length, only the box's bytes change, still lossless.
- Box ids were remapped once to the table-aware extraction (`remap`: per script the older boxes are a subsequence of
  the newer; 7 ids moved, 2 boxes new).
- **Result**: 1,924 dialogue boxes rewritten (of 4,614) in 175 scripts, 216 built-in strings (of 533). Every
  rewritten script rebuilds and reads back with exactly the intended text in every box (all 175 checked); script 0
  grows 2 bytes, the largest growth is 302 bytes (178); the four arena scripts keep their exact length. House
  rules from the consistency pass: money as digits with "Bits" ("500 Bits"), stat changes as digits, "items"
  lowercase in prose, glossary names (cups: "Metalic Cup" as the game spells it).
- Bugs found on the way: `box_ops` rendered menus without labels, so they came back as BYTES and the boxes of the
  in-place scripts were paired with the wrong instructions (found by the consistency helper; fixed, and checked:
  matcher and extraction agree on all 212 scripts); `dw1_ytext.py patch` gave unnamed list entries (text-matched by
  gen_text) the name of the entry above (found by the built-in text helper; fixed: they follow their named entry
  by text).
- Content calls the helpers made beyond wording (flagged for the user): text corrected to what the code does
  (DV Chip E gives +1000 max HP and MP, not Offense and Speed; restaurant stat lines 218:61, 218:64, 217:17;
  205:47 "ten days"; 201:54 "two hundred ten"); hidden text after `{0000}` units made visible (54:34 MetalGreymon
  -> SkullGreymon hint, 219:1's "Not now" option, 221:33).
- Retail oddity found by a helper (inferred from `showTextbox`, not checked in game): some boxes contain `{0000}`
  units; a 0x0000 ends the drawn line, so text after it on that line never shows (scripts 26, 41, 54, 82, 135, 206,
  219, 221). The rewrite keeps the units and drops the hidden leftovers.

### 28.3 Second pass (2026-10-27)

- **Why**: playing the first pass, the user found sentences that still made no sense and asked to "keep what they say,
  just make it make sense". The first pass had fixed the grammar line by line; lines that were grammatical but wrong
  for their scene (wrong person, answering nothing, contradicting what the script does next) stayed.
- **`dw1_speakers.py`** (written by the lead): finds which screens run each event script and which Digimon stands at
  each talk id (map NPC records, the map head's and the script's own SET_DIGIMON) and writes annotated copies
  `work/out/text/scripts_ctx/NNN.txt` (a speaker header, the name on each SET_DIALOG_OWNER) plus `speakers.json`.
  Known limits: shared and menu scripts show `?`, and a SET_DIGIMON swap mid-scene can mislabel a speaker (script 22's
  0x05 / 0x06 are Unimon / Vademon; 147's 0x09 is MetalMamemon).
- **Context-first rule** (`TEXT_STYLE.md`, "Second pass: context first"): every box is read in its scene: who speaks,
  to whom, what just happened (battles, warps, walks, menus and where they jump), what comes next. Good lines stay.
  Each batch logged every change with its reason, and an uncertain list, in `work/out/text/review_v2/NN.md`.
- **Batches** (8 helpers, counts from their logs; retail boxes newly fixed / first-pass rewrites revised): 00: 49
  (41 / 8), 01: 47 (38 / 9), 02: 55 (30 / 25), 03: 50 (34 / 16), 04: 55 (34 / 21), 05: 53 (39 / 14), 06: 47
  (32 / 15), 07: 38 (30 / 8). In effect 392 boxes changed: two of 07's ids already had the same text in 06's file.
- **Consistency pass** (one more helper, log `review_v2/consistency.md`):
  - Duplicates: 30 ids of scripts 177 and 212 sat both in their owner's file and a neighbour's (the first pass had cut
    the batches differently). Kept only in the owner's file (`batches/NN.json`); the merged text (name order, last
    wins) is identical for every id before and after.
  - Every uncertain item settled against the scripts and the decomp, among them: the Mansion Key box is a pickup
    (GIVE_ITEM right before it); the Amazing Rod leaves the bag but trigger 46 (`TRIGGER_HAVE_AMAZING_ROD`,
    `getBestFishingRod`) keeps it usable; the Insectoid contest box only shows on the contest day itself (DAY is 0-29,
    the menu shows DAY + 1); the maze's wrong-spot box (random hiding spot, warp back); the rebirth egg prompt back to
    retail (the user's screenshot: it sits above the five-egg box). One owner problem left for a script edit: script
    8's first Market Manager line is owned by the Tamer (needs owner 0xFF and the name tag, i.e. new control units).
  - Cross-script: the game's parallel copies of one scene now agree (Myotismon's dinner 54 / 183, Analogman's
    apparitions 47 / 63 / 100, Jijimon's house 165 / 178, Unimon 22 / 189, the circles 22 / 190, the bandits' ambush
    43 / 123); the partial Meat branches of 164 follow 207; one name per thing (Meat farm, Medal, the Insectoid
    contest); times written as in the Arena script.
  - One more read of the early game in story order (opening, Jijimon's house, File City and its shops, Native Forest
    to Geko Swamp).
  - 47 boxes changed (19 retail, 27 second-pass texts, 1 back to retail); 3 open questions for the user (the original
    meaning of three lines).
- **Check**: `dw1_text.py check` over all eight files together: 2211 boxes, no problems. Script 0 is 24778 bytes
  (limit 25000); the in-place scripts 102, 168, 209 and 213 keep their retail length. 2211 dialogue boxes are now
  rewritten (1924 after the first pass).
- **Build [V]**: `g11_test` disc with `--text work/out/text` (the built-in strings helper's 228 rewrites included):
  problems 0, `text: 2211 boxes rewritten in 193 scripts`, `ytext: 229 built-in strings rewritten` (one unnamed yaml
  entry shares a named one's text). Read-back from the image (DG.SCN and MAPHEAD.SCN at their DW12.BIN offsets): all
  193 rewritten scripts are byte for byte what `apply_script` makes, and every intended box text is in them. Exe:
  native_build with `work/patches/g11_test.diff` (it carries the yaml edits), imports KERNEL32 / msvcrt / SDL3 /
  USER32 only, the new strings are in it; `work/dw1` clean afterwards. g11_play untouched.
- **Spot checks [V]** (hidden native runs on g11_test from a copy of its save, test hooks; pictures kept in the
  session scratchpad):
  - Shown as intended: the Mansion Key pickup box (trigger 110 set after it), ShogunGekomon's two rod boxes (trigger
    46 set, the rod leaves the bag; that fishing still works is from the code, `getBestFishingRod`), the maze's
    wrong-spot box and the warp back to the entrance (pstat 0x74 forced, trigger 236 cleared by `--poke`), the egg
    prompt above the five-egg box (retail text, after a death of old age), the Merit trader's greeting, the
    Gekomon scene in Geko Swamp (the Gekomon walk into view about a second after the Tamer's question appears, while
    it is still on screen; kept).
  - Script 8's first Market Manager line: the stopgap shows under the Tamer's name as written; the clean fix is a
    script edit (owner 0xFF and the narrator's name tag, as on the Manager's other boxes), then the text goes back
    to the Manager's words. Not done.
  - Built-in text: the shortened slot-confirm and overwrite-confirm lines fit their windows (the overwrite view was
    forced with `--poke` on TARGET_MENU / MEMORY_CARD_ERROR: the native card never reports a new card, so it is
    otherwise out of reach); the slot list's not-used label is visible. The sleep menu's second option (retail
    string, 144 px) is cut at 84 px (renderSleepMenu): needs a shorter string (about 80 px) or a wider menu.
  - **Broken, needs code [V on g11_test; same code in g11_play]:** the battle-end MP bonus message
    (BTL_STR_MP_CONSUMPTION_BONUS and its pieces), shown when the partner's Brains passes 700 / 800 / 900 / 999 at a
    battle's end (forced with Brains 699 and the enemy's recorded Brains poked to 999). BTL_appendMPBonusText (US)
    joins its pieces into one row (no `#R`), wider than the 156-px box (cut inside its first sentence), and adds 4
    to BATTLE_END_BOX_LINE_COUNT for that one row; the renderer then reads on past the string (the US end check
    compares with the character '0', 0x30, checked in the asm, not NUL), draws a row of fallback glyphs and the box
    never finishes: game state 2 for 5600 VBlanks with Cross pressed every 45 (softlock). For 10 % / 20 % the '0' of
    the number would stop the text for good [inferred]. The US font has no '%' glyph (fallback glyph) [inferred from
    CHAR_TO_GLYPH_TABLE]. Retail US has the same code, so likely the same there [inferred]. Fix (not done): `#R`
    between the two parts, the line count matching the rows, the end check against NUL, a first row that fits
    156 px, no '%'.
  - Seen on the way [V]: a space after a comma or full stop is drawn only 4 px after the mark (the US font's comma
    and stop sit at the right of their 5-px cell), so such pairs read almost joined; retail font metrics, the same
    with retail text. A code change (a wider comma / stop advance) would fix it everywhere; not done.

## 29. G10: the Diaboromon line from the user's glTF models (2026-10-16)

The user's design (PLAN.md "Diaboromon line"): a secret sixth egg (a Numemon that loses its last life, 20 %) ->
Tsumemon (Fresh) -> Keramon (Rookie, skipping In-Training) -> Infermon (Champion) -> Diaboromon (Ultimate), a closed
line with strict requirements. Types 201 TSUM, 202 KERA, 203 INFE, 204 DIAB (species.json order).

### 29.1 Models (user-supplied GLBs in `work/vendor/<name>_glb/`, git-ignored; parsed only, never run)
- Sketchfab rips by LorisC93 (CC-BY-4.0: credit if the mod is ever shared) of a Bandai game's models (clip names
  `chrNNN_xx01`). Each has a black inverted-hull outline shell (material `MTR_line01`, untextured): dropped. One skin
  (35-60 joints, many "_end" leaves and attachment points TP01/CP01/GP01/FP01 without weight), linear clips with
  animated scale, one 256 px texture (Diaboromon 512).
- Clips [V, contact sheets `work/out/glb_clips/`]: `bn01` battle idle, `bv01` victory, `ba01`/`ba02` attacks,
  `bs01` special, `bd01` light hit, `bd02` knocked down (ends lying: faint), `bd03` getting up, `bg01` guard, `br01`
  run, `fe01`/`fe02` field emotes (Infermon's `fa01`: a 28 s field loop). Map used: 0 idle `bn01`, 10 cheer `bv01`,
  100 faint `bd02`, 90 `bd03`, tech casts 50 `bs01`, 60 `ba01`, 70 `ba02`, finisher 80 `bs01`.
- **`glb_skin.py`** reads a skinned GLB as a species source with the interface `dw1_new_species.py` uses for DW2
  (`n`, `parents()`, `bones` with verts/norms/tris, `track(clip)`):
  - Joints: those with skin weight; the least weighted merged into their nearest kept ancestor (leaves first, left
    and right together, names `_L`/`_R`) until bones + tech anchors fit the 34-bone partner limit (27 here).
  - Rigid parts: each vertex to the kept joint with the most weight, each triangle to the bone most of its corners
    belong to; vertices in that bone's frame through its inverse bind matrix. The idle clip's first-frame scale is
    baked into the vertices (Infermon runs every clip at 1.5x: no scale channels then).
  - Tracks: clips sampled at 30 fps; per kept bone the local transform to its kept parent (bone 0, the DW1 root, at
    the origin), axes turned 180 degrees about x (glTF y up / +z front -> DW1 y down / -z front, no mirroring);
    `dw1_anim.decompose_f` + Euler unwrap. Verified: the parts posed by these tracks through `dw1_mmd.world_matrices`
    match the glTF's own joint transforms exactly (max 6e-7 units).
  - DW1 scale words are s16 at 4096 = 1 (under 8x). Infermon's attack pulls its legs in by scaling the upper legs to
    2 % and the feet up 50x: clamped to bones >= 0.15 and <= 7.5x their parent (the legs still tuck away).
  - Size: the idle pose's height = the template's bind-pose height x `size`.
- **`dw1_new_species.py`**: a `.glb` and a clip map in place of the DW2 folder and id (plus `--name`, `--tris`);
  per-species moveset keys are the stem for GLB species. All 20 earlier species rebuild byte-identical (MMD, TIM,
  JSON) after the change.
- Templates (body plan, slot layout, walks, care, tech anchors): Keramon Patamon (31), Infermon Kuwagamon (51, four
  arms on two legs), Diaboromon Devimon (6). Tsumemon: `dw1_species_rigid.py` on Botamon (1) like Dodomon (it now
  drops outline shells and takes `--tris`).
- Undecimated sizes (outline dropped): Keramon 2936, Infermon 1860, Diaboromon 3678 triangles; mesh alone 85-159 KB,
  over the 100,352 B partner buffer. DW2 species use 15-25 KB of mesh, so the GLB models are decimated
  (`mesh_decimate.py`) to about 700 triangles. Diaboromon's 13 techs (Devimon's list) need about 79 KB of animation
  at the loosest tolerance.

### 29.2 The secret egg [V code; data by a helper]
- Six separate eggs would make TAMA.TMD 42,012 B: over its 19 sectors and the 38,920 B load buffer. The sixth egg's
  6 object entries reuse the fifth's primitives (36 objects, 35,724 B, padded to the retail 38,892 B); its colours
  are TAMA.TIM CLUT row 499 (near-black shell, bright purple stripe), which `DOOA_tickRebirth` copies over row 497
  (the fifth egg's) at the rebirth's first tick when `eggSlot == 5` (`g10_egg_patch_sources.py`). The egg is drawn
  untextured until frame 100, so the copy lands first; TAMA.TIM is read again at the next death. The box stays at
  five eggs. Preview: `work/out/previews/g10_eggs.png`.
- The pick (`g10_line_patch_sources.py`, dooa.c `DOOA_getSequenceState`): with no lives left there is no box; the
  partner entity is still the one that died (`reincarnatePartner` runs at the hatch), so `type == 11` (Numemon) and
  `rand() % 100 < 20` give slot 5, else `rand() % 5` as G8. `REINCARNATE_BABY_TYPE[6]` ends with Tsumemon.
  `g3_build.py --egg-chance N` sets the odds (tests: 100).

### 29.3 Evolution rules
- Tsumemon -> Keramon in `getFreshEvolutionTarget` (Fresh at 6 hours; Keramon then counts as a Rookie, 72 hours on);
  Tsumemon hatches with Botamon's stats.
- Requirement flags (`calculateRequirementScore`; the flags byte used only 0x01 and 0x10): 0x20 = every part needed
  (score < 4 -> 0); 0x02 = happiness must be below the value. Stored as 0 for "unhappy" (-1 reads as "none"):
  happiness < 0 is where the status screen's face turns red (game_menu.c draws the happy face for `>= 0`).
- `g4_proposal.json`: `"all": true`, `"happiness": "<0"`; Keramon's empty `req` = an unused row (fixed evolution).
  `g4_patch_sources.py`, `g4_evo_sim.py`, `evo_aim.py`, `g4_design_doc.py` know both; the design doc accepts the
  Fresh -> Rookie skip (`"skips_level"`). Aim check: Keramon -> Infermon and Infermon -> Diaboromon 100 % when aimed.
- Chart: a Fresh without In-Training sits on its Rookie's row; Champions got a 6th column (Infermon is the 36th; frame
  padding 3 -> 2 px keeps the chart 316 px wide).
- Test menu: Partner page "Lives" (0-3; `--stat N:lives=V` in hidden runs).

### 29.4 Sizes and the species build folder
- Budgets (species.json `tris`, `bones`): Tsumemon 500 triangles (MMD 33 KB, Dodomon 31 KB); Keramon 700 / 27 bones
  (97.6 KB, tolerance x2.5); Infermon 600 / 24 bones (99.5 KB, x5: 27 bones / 500 let painted spots show through the
  flattened domes, 22 / 700 left stiff legs sticking out); Diaboromon 700 / 27 (99.7 KB, x4). Techs on the same glTF
  clip share their first tech's timing (stored once, as G6's twins): Infermon's 11 techs are 4 animations.
- `mesh_decimate.py` (by a helper): quadric edge collapses to existing vertices, keeping UV seams, borders, hard edges
  and bone-group borders; triangles weighted by texture detail. Groups here are the final DW1 bones.
- Found while building: four models in `work/out/species` (APEM, CRAB, GOMA, TRIC) differed from what the tools make
  now. APEM, GOMA and TRIC as rebuilt equal the play disc g3_wipe's; Crabmon on g3_wipe (tech slots 0x33-0x35:
  other timing sources, a 24 KB finisher) cannot be rebuilt by the current tools on a clean tree (they give 2.2 KB),
  so `work/out/species/CRAB/CRAB.MMD` is the disc's copy (the tools' version in the session scratchpad). All 20
  earlier species in the folder now match g3_wipe byte for byte. A later `build_species_batch.py` run replaces CRAB
  again: restore it from the disc or decide which is right.
- species.json and g4_proposal.json are shared by every disc: the next g3_wipe build takes the new line too.
- Textures: `tex_palettes.py` (by a helper): triangles grouped into up to 15 palettes of 16 colours (k-means over
  palettes with a seam cost), texels shared between palettes take the index that suits all of them; the GLB
  species get the whole 256 x 128 slot (Tsumemon 4 palettes, Keramon 6, Infermon 15, Diaboromon 10). The baby
  builder uses it only with `--multi-palette` (species.json `multi_palette`), so Dodomon and Dorimon stay as they were
  (verified byte-identical). Diaboromon's 512 px texture squashed 4:1 vertically thins its eye; repacking UV islands
  would fix it (not built).
- `build_species_batch.py --only STEM,...` rebuilds just those (keeps the disc's Crabmon).

### 29.5 Bug found: the evolution scene's shard scratch [V, crash in a hidden run]
- `EVL_buildShardSet` (evl.c) copies each shattered bone's vertices and primitive centres (6 B each) into
  `EVL_D_80066274` (5436 B = 906 entries) and never rewinds during one evolution; `EVL_D_800677B0` (flash data, 484 B)
  and then the bone order table `EVL_D_80067994` follow it. Keramon needs 1581 entries: the order table was
  overwritten, `calculateBoneMatrix` read a garbage bone, crash (native: access violation in `calculatePosition`).
- Several earlier mod species are slightly over 906 (Flamedramon 984, Veemon 978, Mushroomon 966 ... up to 986 fits
  before the order table): they spill into the flash data only. The fix (g10_line_patch_sources.py): a bone whose
  shards no longer fit returns -1 before writing (it vanishes without shards). The death scene's shards (DOOA)
  already check their buffer.

### 29.6 Verified (native g10_test, hidden runs from the user's save; `--egg-chance 100`)
- Numemon with lives 0 and lifetime 0 dies; the near-black purple-striped egg appears, breaks into purple shards and
  Tsumemon (type 201) hatches in Jijimon's house; the naming prompt follows.
- Tsumemon -> Keramon (preview "evolves into Keramon", then type 202). Keramon -> Infermon blocked by discipline 50,
  by 3 care mistakes, by 66 kg; allowed at 2 / 95 / 64 kg; evolves (203). Infermon -> Diaboromon blocked by
  happiness 0, by happiness -1 with 11 care mistakes, by 36 kg; allowed with happiness -1, 10 (5) care, 35 (30) kg;
  evolves (204). The happiness face is red at -1.
- All three big evolutions play their scene without a crash after the fix; the Tamer-level award box ("Tamer level
  went up!!!") stops game time until dismissed (normal: it held an evolution in one run).
- Chart: Tsumemon in the Fresh column on Keramon's row, Infermon among the Champions (its icon is tiny: the wide
  spider legs), Diaboromon among the Ultimates.
- Not tested: a PS1 emulator (the PS1 build compiled and fits); the 20 % odds (code-read only); Diaboromon's or
  Infermon's techs in battle; care/battle animations one by one.
- Test hooks: `--menu` holds 64 entries now (16 before: the 17th was dropped silently); more print a warning.
- Test menu, Evolution page, row 4 "Lose all 3 lives now" (Enter twice; the user asked for it): lives 0 and lifetime
  0, as the game does after the last lost life; the partner dies once the menu closes and the game picks the egg.
  Verified: on a Numemon it gives the secret egg and Tsumemon (g10_test). Only the g10_test exe has it so far (the
  g3_wipe exe needs its disc rebuilt first: its ELF copy).
- `work/tools/play_g10_test.bat` with its own saves folder (a copy of the g3_wipe save).

### 29.7 User playtest fixes (2026-10-16): Infermon's legs and eyes, sizes
- The user raised Tsumemon from the secret egg up to Diaboromon. Infermon showed its upper legs and feet but no
  lower legs or eyes; Keramon and Diaboromon looked a bit small.
- **Cause [V]:** joints merged into a kept ancestor (to fit the bone limit) had their geometry placed through the
  kept bone's inverse bind matrix, i.e. where it sits in the **bind pose**. Infermon's legs are straight in the bind
  pose and bent at idle: its merged elbows/knees stuck out straight while the next bone (the lower leg) hung from the
  real, bent knee, so the lower legs sat down at the feet (traced in the native renderer: every part drawn, none
  culled or dropped; the lower legs drawn between x 250..258 near the feet). The eye joints, merged into the head,
  sat at their bind-pose place. The previews' angle hid the gap.
- **Fix (glb_skin.py):** every vertex is placed where the glTF's full skinning (all joints, by weight) puts it at the
  idle clip's first frame, then fixed in its bone's frame there. Checked: the parts at idle frame 0 match the full
  skinning exactly (Infermon, Diaboromon 0.000 units; Keramon 0.7).
- **Merging by motion:** joints are merged by how little their geometry would stray, over all clips, if it moved
  with the kept parent (left and right together), not by skin weight. Infermon keeps its elbows and knees (stray in
  its idle 37 units max, at 50/50-weighted joint rings that rigid parts cannot blend; was 52 plus the gap).
- Sizes: Keramon 1.5x (height 300, the Tamer's; Agumon 250), Diaboromon 1.4x (569; Megadramon 500, WarGreymon 597;
  640 triangles to stay under the buffer at that size, 98.7 KB). Devimon's tech effects need bone 27, so Diaboromon
  needs at least 27 bones.
- Native test hooks: `--trace-gs N` logs each GsSortObject4 call for a few VBlanks (triangles drawn, back-facing,
  dropped for a GTE flag, screen extent); the position log has the partner's animation id and frame.
- Verified (hidden runs, g10_test): Infermon's legs whole and its eyes in place in the field (HD shots); Keramon ->
  Infermon -> Diaboromon evolve without problems; all three compared with the glTF's own idle pose
  (`work/out/glb_check/compare_*.png`).

### 29.8 Second playtest: legs still breaking, eye missing, Diaboromon's hands (2026-10-16)
- The user saw Infermon's legs still come apart at times (and joined oddly), no eye, and parts of Diaboromon's hands
  missing. Four causes, each verified with a tool or the native renderer:
  1. **Merged joints still bent in the model's own clips** (`track`): a kept bone's offset from its kept parent
     changed when a joint merged between them (an elbow) bent, by up to 140 units in Infermon's legs. Now every bone
     but the top one keeps its idle offset: parts stay joined, a merged joint does not bend.
  2. **Seams far from the joints** (`species_seams.py`: worst gap per animation at points two parts share at
     idle): a smooth skin weight reaches far along a segment, so the foot part took the lower third of the leg (a
     seam 60 units from the ankle; idle gaps up to 50 units). Triangles are now cut at a plane through each joint,
     square to the bisector of the incoming and outgoing directions (`_hinge_bones`; a cut square to the parent bone
     put Diaboromon's folded-back shins on the thigh). Idle gaps now 13-16 units.
  3. **Template emotes**: the happy / unhappy idle gestures (0x05 / 0x07, every few seconds in the field) came from
     Kuwagamon / Devimon / Patamon and swung joints these bodies cannot follow; the GLB species now play their own
     field emotes (fe02 / fe01; moveset `slots_by_dw2` by stem, clip ids 11 / 12).
  4. **Eyes and the PS1's draw order** (`species_sort_check.py`, and a painter's-order render): no depth buffer,
     triangles sorted by average depth into 16-unit buckets (`OTZ = 341 * (z0 + z1 + z2) >> 12`, `>> 2`; in a bucket
     the first linked is drawn last). Infermon's eyes sit in sockets and were painted over from the front. Eye
     geometry (joints named *eye*) is pushed 8 units out along its normals and linked first in its part.
- Also: a kept joint left without triangles is now replaced by keeping more joints (Diaboromon needs 27 bones for
  Devimon's tech effects).
- Native: `--trace-gs N` (libgs.c) logs per object the triangles drawn / back-facing / dropped and their screen
  extent; it showed every part drawn (nothing culled or dropped), which pointed at the geometry.
- Remaining (rigid parts cannot stretch like skin): gaps of 20-45 units where joints swing hard in the borrowed
  walk / victory / tech animations and in Diaboromon's finger spread.
- Sizes: Keramon 100,100 B, Infermon 100,114 B, Diaboromon 97,758 B (buffer 100,352).

### 29.9 Third playtest: eyes sticking out, Diaboromon's hands (2026-10-16)
- **Eyes:** pushed along each vertex's own normal, the small round eyes swelled and stuck out. Each eye (the geometry of
  one *eye* joint) now moves as a whole along its average facing, 2 units; with the eyes linked first in their part,
  0-2 units already show them from every side in a painter's-order render (`work/out/glb_check/eye_push_*.png`).
  In game (HD shots): green eyes in the sockets, flush.
- **Diaboromon's hands:** the hand plates were decimated from 44 triangles to 4: a flat diamond, invisible edge-on,
  so the claws looked loose. 640 triangles were at the decimator's floor for this model (about 563), and per-triangle
  weights cannot protect a smooth part (a flat region's collapses cost nothing). Fixes:
  - `mesh_decimate.py` `min_group_tris`: no collapse takes a group below its floor; `glb_skin.py` gives every bone
    `min(all, max(12, 10 %))` of its triangles (30 % pushed the totals far over budget).
  - Diaboromon's template is now **SkullGreymon** (26): its tech effects use bones up to 4 (Devimon's up to 27 forced
    28 bones), so Diaboromon fits in 22 bones (head with neck, ankles merged) and spends the bytes on 900 triangles
    (99,204 B, tolerance x4). Its placeholder techs and specialties are now SkullGreymon's (Battle / Ice / Mech, 14
    techs; tech effects are looked up through the template). Size 1.05 of SkullGreymon = height 573.
  - Verified: the hands compared with the original from 4 directions (`zoom_diablomon_J_te_L_016.png`); in game the
    arms, hands and claws stay together through idle, walk and the emotes; idle seam gap 4.6 units.
- Remaining: Diaboromon's own arm-spread emote and the borrowed victory pose open the finger joints up to ~59 units.
- Tools: `species_sort_check.py` (wrong pixels from the PS1 draw order vs a depth buffer, per bone pair),
  `species_seams.py` (seam gaps per animation).

### 29.10 Fourth playtest: Infermon's back legs (2026-10-16)
- The user saw Infermon's back legs pulled out of the body in the field; my idle-only previews did not show it
  (the user pointed that out). The seam check over every slot: 47-97 units at the back-leg sockets in the walk,
  the unhappy gesture, Kuwagamon's emotes and hits.
- Causes: (1) Infermon's top joint (centre) and its belly joint sit at the same place; the body was cut in two
  there, and the legs hung from the centre while the belly part tilted. `keep_joints` now merges the top joint into
  a kept child closer than 3 % of the height (Infermon, Keramon: one body bone; Diaboromon's two are 7 % apart and
  stay; its build is byte-identical). Its own parent map replaces walking the glTF tree. (2) Kuwagamon's slots
  swing four arms; mapped onto Infermon's legs they lever them out of the body.
- Infermon now plays its own clips there (moveset `slots_by_dw2` INFE; species.json clips 13 = br01 run,
  14 = bd01 light hit): walks 0x02-0x04 / 0x23 / 0x24 br01; scolds and unhappy 0x0c / 0x13 / 0x19 fe01; training
  0x15 / 0x18 / 0x1b fe02; hits 0x28 / 0x29 bd01. Worst gaps now: unhappy 1 unit, walk 64 (the run cycle's own leg
  reach), victory 37, idle 14.
- Verified in game (g10_test, happiness -80): the unhappy gesture repeats with the legs attached.

### 29.11 Fifth playtest: legs paper-thin or invisible from some angles (2026-10-17)
- **Cause [V]:** DW1 draws only front faces (GTE NCLIP > 0). `glb_skin._parts` chose each triangle's front from its
  vertex normals. Decimation leaves thin-part triangles whose carried normals point against the face (Infermon: 0
  of 1860 before, 23 of 599 after, mostly legs); those were turned inside out and culled from outside: a leg
  segment missing sides looks flat from one side and vanishes from another.
- **Fix:** the winding decides (glTF fronts are counter-clockwise; the axis turn is a rotation, so every triangle is
  reversed for DW1); a triangle whose normals disagree with its winding also gets its other side (the sources are
  double-sided materials). `glb_skin.FACING_BY_NORMALS` keeps the old rule for comparisons.
- **Check:** `species_holes.py` (per part, the share of its outline its front faces cover from 12 views across its
  long axis; absolute values are low for every converted Digimon because parts are open shells, so compare builds):
  Infermon's worst leg parts went from 0.12 / 0.18 / 0.43 to 0.81 and up. In game (HD, walking in the meadow):
  legs solid from the side and the front.

### 29.12 Sixth playtest: tech animations out of sync with the damage (2026-10-17)
- The user: Infermon first waits, then attacks, while the damage lands during the wait.
- **How a tech is timed [V, battle_main.c]:** `BTL_startQueuedMove` starts the tech animation and its effect script
  (`BTL_setupMoveExecution` -> `BTL_startEFE`) together; the damage comes from the effect script's attack object
  (`addAttackObject`) on a frame of its own. The template's animation for the tech is drawn to match.
- **Cause:** the glTF species' tech slots stretched one attack clip evenly over the template's frames, and techs on
  one clip shared the first one's timing. Infermon's special clip winds up for a third of its length; its strike
  came up to 12 frames (0.6 s) after the damage.
- **Measured hits [V]:** `DW1_HIT_LOG` (native: each tech animation start and each attack object, with the VBlank)
  and `--moves N:S0,S1,S2` (equip animation slots) give one hidden battle per tech (Native Forest): 30 battles,
  `work/species/tech_hits.json` (tech -> first hit frame; the same tech hits on the same frame within 1-2 frames for
  every Digimon, and the new animations did not move them, so the timing belongs to the effect).
- **Fix (dw1_new_species.py, glTF species):** each tech's target is the template animation's fastest moment before
  its hit (`anim_strike.py`; without a measured hit, before the last 15 %, where animations snap back to idle).
  Each tech plays the attack clip whose own wind-up and follow-through fit that best (1.5 source frames per DW1
  frame), warped piecewise so its strike (fastest moment of the converted bones, not the glTF's stretching joints)
  lands on the target; a wind-up needing more than 2x is cut and eased in from idle, a long follow-through cut and
  eased back. Techs whose targets are within 3 frames share one animation (stored once).
- Result: every tech's strike on its target (0-1 frames) and at or before its hit (Kuwagamon's own animations
  strike 0-3 frames before the damage too). Sizes: Keramon 99.1 KB, Infermon 98.8 KB, Diaboromon 100.2 KB (900 ->
  880 triangles and a looser tech precision step, x12, so the extra animations fit).
- Verified in game: Infermon's whirlwind tech lunges on frames 16-19 with the hit on 19; its first tech lunges on
  4-7 with the hit on 10.

### 29.13 Seventh playtest: Infermon's walk, feet, eyes and frozen gestures; a bigger model budget (2026-10-18)
- The user: the walk glides; the eyes still pop out a little; the foot cups are wrong (back spike loose, no front);
  the idle foot shuffle looks broken; the walk spreads the legs too much ("maybe 10 % smaller"); it freezes (needs
  a happy idle); the legs join the body oddly. Later: "feel free to be more generous with the budget. No need to
  confine ourself to the limitations of 1999 unless it ruins the vibe".
- **Loops drifted [V anim.c `tickAnimation`: the end-of-loop jump moves the instruction pointer, never the pose].**
  DW1 animations are deltas, so a loop whose last frame is not its first drifts every cycle. Infermon's walk began
  with 6 frames eased in from idle (`blend_in`), which a loop replays: 320 units a cycle (the gliding). Retargeted
  condition and training loops of every built species drift too (0x13 / 0x17-0x19: 25-370 units a cycle; 0x13, the
  unhappy gesture, plays until the mood changes [V partner.c `updateConditionAnimation`]). Fix: `dw1_anim.close_loop`
  on every forever loop (a last frame with the same rotation takes the first frame's angles: `unwrap_euler` can end
  a loop on the other Euler solution; other gaps ramp over the cycle); no `blend_in` in loops; a glTF loop's repeated
  end frame dropped. Retail templates drift 0-22 (`loop_drift` check, scratch).
- **Frozen gestures:** a species' own clip in a template slot that is a complex stream was held as one pose
  (Infermon's happy gesture 0x05, unhappy mood 0x13, training 0x18, scold 0x19; Diaboromon's unhappy 0x07). Such a
  clip now plays at its own length, looping where the template loops forever.
- **Sinking:** the rigid legs (joints merged away do not bend) reached 66-94 units under the floor in the walk;
  `ground_fix` moves the body per frame so the rigid parts' lowest point is the glTF's own skinned lowest point (all
  glTF clips).
- **Gliding [V anim.c: the root bone's momentum moves the entity]:** the body moves at Kuwagamon's speed (walk 20
  units a frame, run 45). Infermon's run cycle once per loop left its planted feet at half that. `cycles_by_dw2`
  (2 per walk / treadmill loop, 3 per run) and `plant_feet` (each grounded foot held on one spot of the ground
  against the root motion while it is down, through `foot_ik`): the best grounded foot slides 1.8 units a frame
  (body 20; run 4.2 against 45), was 12-15. Infermon walks on its back legs; its four arms stay raised (its own run).
- **Budget [user]:** the native port now loads partner models into native buffers: `game/model_room.c` (partner
  MMD 512 KB instead of `PARTNER_MODEL_BUFFER`'s 100,352 B; the evolution / hatch staging area instead of the fixed
  0x80020000, where a big model would run over other data; the evolution shards' scratch instead of 5436 B), the GPU
  packet areas in `libgs.c` (0x60000 instead of `GS_WORK_BASES`' 0x14000, a log line if a frame ever passes 0x14000),
  through `native_build.py` EXACT_FIXES / MOD_FIXES. The builder takes `--max-mmd` (species.json `max_mmd`). Such a
  disc needs the native exe (on a PS1 or an emulator a big model would overrun memory).
- **Infermon is now its whole PlayStation model** (the glTF is DW2's: 1860 textured triangles, no decimation), 31
  bones (+ 2 tech anchors = the partner limit of 34; merged: eyes, the inner arm joints, the knees), full animation
  precision: 266 KB. The foot cups and the body's leg sockets are whole. Size 0.9 (user).
- **Idle foot shuffle:** with knees merged the rigid legs could not follow the body's sway: standing, the feet slid
  8-38 units (the glTF's stay within 2). `foot_ik` (species.json `foot_ik`): each ground-touching limb's joints turn
  (damped least squares) so its foot joint is where the glTF puts it, the foot keeping its world orientation: 5-13.
  Not on the walk clip (the glTF's run plants for DW2's pace: pinned to it, the walk slid 12 a frame).
- **Eyes [painter's sort, no depth buffer]:** eyes link first so they draw last in their depth bucket (else the
  socket hides them), which also drew them over the mask rim from the side. `eye_rim` 2.5: faces within 2.5 eye
  radii and over half a radius in front of an eye's centre link before it; `eye_push` 1. Over 24 views: eye drawn
  over nearer faces 91 -> 46 of about 600 eye pixels, hidden by farther ones 0 -> 5 (`eye_sort`, scratch).
- Moveset: the treadmill run 0x1b (trn_hp.c, played in place) uses Infermon's run clip, not a field gesture.
- **Keramon, Diaboromon:** rebuilt with the loop, frozen-gesture and ground fixes and full animation precision
  (budget 256 KB, meshes unchanged): 130 KB and 150 KB. Their worst seam gaps were the drifting loops (115-146) and
  are gone; the rest match their approved builds.
- **Verified (native g10_test, hidden runs from the user's save):** evolving into Infermon (shards, staging) with no
  crash; following the Tamer and standing (cups planted, eyes in the mask); a battle with its techs (no frame over
  0x14000 packet bytes); at happiness 90 the idle alternates with the happy gesture (all 68 frames).
- **Open:** the approved DW2-based species have the same drifting condition / training loops (Triceramon 0x13: 315
  a cycle, Flamedramon 175): a rebuild fixes them (their bytes change). Keramon and Diaboromon could take their whole
  models too.

## 30. Test menu: learn every technique; sourcing art for new areas (2026-10-18)

### 30.1 Learn every technique (test menu, Partner page, last row)
- `Dev_LearnAllMoves` (game/devmenu_game.c): `learnMove` for ids 0-0x39 (the technique chart's cells, game_menu.c;
  two pairs share their bits, as in the game) and the mod's 122-127 when some Digimon's list holds them (none in a
  vanilla build): 64 in g10_test. The row shows how many of its own list's techniques the partner knows. A Digimon
  can equip only techniques its own list holds (each has an animation slot): Infermon 10.
- Verified (hidden run): "Learned all 64 techniques. Infermon can use 10 of them"; the Digimon menu's tech chart is
  full. Side effect: the game then awards its every-technique medal (on the save if the player saves).

### 30.2 DW2's art [V: decomp + decoded files, work/out/dw2_city, work/out/dw2_arenas; git-ignored]
- **City (stag2000):** 40 map records in file 0x309 (`Stg20MapFile`, 36 B; entry = game mode low byte - 1). Each
  background (`bgFileId`: 0x10A, 0x112-0x134, 0xAE, 0x458, 0x456, 0xD11) is ten 8-bit TIMs of 64 x 256, drawn side
  by side (`Stg20_MapBgDraw`): a 640 x 256 panorama that scrolls with the tamer, over a 24 x 24 walk grid (`bits`).
  All 40 are sci-fi interiors (labs, server halls, an arena, a game room): **no houses**.
- **Battle arenas (stag3000 `Stg30_FightBgModels`):** 3D models E29-E2E (one per dungeon element: a tiled corridor
  in six colours) and D77 (the city battles' green data grid with falling data): static one-part models that
  `dw2_model.Model` reads, so they render from any camera.

### 30.3 DW2 city rooms as DW1 screens [agent report; overlays checked by me]
- DW2's city camera (games/dw2/src/stag2000/camera.c:41-48): GsSetRefView2 eye (0, -0x5D00, -0x5A00) -> (0, 0, 0),
  H 0x5A0 in 640 x 480 GTE units, halved on the 320 x 240 city screen (main/model.c:669-686): 720 effective; the
  panorama's column 320 / row 128 is the projection centre (mapbg.c). Grid cell (cx, cy): x = (cx - 11) * 0x600,
  z = (11 - cy) * 0x600 (walker.c:191-193); walk bits 3 bytes a row, set = blocked. Overlays on maps 28, 30, 36 sit
  on the painted seams within about 1 px (work/out/dw2_city/grid_check).
- A panorama is exactly a 5 x 2-tile DW1 picture (DW1 already has three: ROOM06, GCAN02, LEOM02). The DW1 setup view
  (25, -2325, -2225, 25, 0, 25), projection 720, reproduces DW2's projection at 5.12 DW2 units per DW1 unit (a DW2
  cell = 3 x 3 DW1 collision cells); DW1 figures come out right-sized (DW2 tamer 1633 units vs DW1 300-332).
- `work/tools/dw2_room.py` (info / check). To do for a playable room (medium; map 28 first, nothing in front of the
  characters): one 256-colour palette for the 10 strip CLUTs (small loss), export to a dw1_map folder, registry;
  later the in-front pieces (map 30's railing) as DW1 map objects, the palette-cycling monitors, the exit row that
  projects just below the picture. D77 (the data grid) renders through any DW1 camera (work/out/dw2_arenas/d77_dw1_*).

### 30.4 New houses: free models rendered into DW1 screens [agent reports; images checked by me]
- Downloads (each in its own work/vendor/web_*/ folder with LICENSE_NOTE.txt; only model, texture and text files):
  Kenney Fantasy Town Kit and Building Kit (CC0, modular), Quaternius LowPoly Medieval Village (CC0, 10 buildings)
  and Medieval Village MegaKit Standard (CC0, painted textures, modular), 43 Poly Pizza models (CC0 or CC-BY 3.0:
  credit needed), Sloyd MushroomHouse (CC-BY 4.0, made with an AI generator). The itch.io packs (Domi PSX Houses,
  Elegant Crow, ace-spectre) were not downloaded: their free-download request was denied by the permission check.
  Shortlist: work/out/house_candidates/shortlist.png.
- `work/tools/prerender.py` (new): renders a model into a screen with its exact camera (verified equal to
  `dw1_map.camera` on four screens), sun shadows, sky occlusion, a ground shadow multiplied into the picture, DW1
  texture swatches cut from backgrounds (`swatch`), a palette fit over day / dusk / night, and writes a dw1_map
  folder with the footprint blocked. `glb_render.py` now reads .gltf + .bin and external textures and shows flat
  colours correctly (its CLI unchanged). Images: work/out/prerender_proto (compare.png, after_three_houses.png).
- Limits: File City South has 6 free palette slots (a third house gets 3); a whole-picture palette rebuild would
  remove that. Models render one at a time (back to front by hand); shadows fall on the ground plane only.

### 30.5 "Scorched Frontier" mood draft for File City South (2026-10-18; the user's pick)
- Theme: the forest south of File City burnt; a crater in the middle with a green data rift (Mt. Infinity's look:
  MGEN screens 166-254, decoded in work/out/maps/mgen); an outpost of charred houses and a watchtower around it.
- Low-fidelity draft, not a game screen: work/out/scorched_draft (0_before_after.png, stages 1-6, scripts/). Steps:
  burn.py (every palette's greens to ash / charcoal: the whole screen burns through its palettes, as DW1 does day /
  night), make_crater.py (a ragged 3D bowl, rim 150 up, floor 480 down) rendered with prerender.py at the screen's
  camera, the houses and a Kenney watchtower chained with prerender.py, then fx.py: the tear from the floor up the far
  wall on the crater's own surface (the floor itself is mostly hidden by the near rim at this camera), filled with
  screen 222's wireframe walls, green glow, veins, rising data bits, circuit cubes with screen 231's maze, embers,
  smoke, a dusk grade. The rift and its glow are full colour: a game version needs the palette rebuild and, for
  glow that moves, map objects or palette cycling.

### 30.6 Battle tower, crater looks, crater visions: designs [agent research; key points checked by me]
- **Triggers [V]:** the save keeps 800 trigger bits (100 bytes of ScriptState) and pstats 0x00-0x22 only (0x23 up
  are not saved). Taken: 200-311 recruited, 364-382 medals, **384-511 shop stock** (`shopFillBuyItemList`,
  script_common.c:683: every item whose trigger 0x180 + id is set is for sale; checked by me), 512-574 raised, 640 and
  650-716 chests / story, 721-764 the mod's raised flags. Free: 627-639, 641-649, 717-720, 765-799.
  **Fixed (2026-10-18):** the mod's 500-504 (city speech, Triceramon joined / met / worked / half-way line) were in
  the shop range (items 116-120 would go on sale); now 770-774 (FCS01.dws, TRISHOP.dws, devmenu.c). A save that set
  the old bits keeps them: clear 500-504 (test menu) if those items show up in shops. Not yet rebuilt.
  Also found: Triceramon's once-a-day pstat 0xD0 is not saved (pstats >= 0x23); Jijimon's house has a second
  version, screen 205 (ROOM10), which the mod's override (218 only) does not cover [I].
- **Scripted battles [V]:** `START_BATTLE` (op 0x66, script_interp.c:1821-1875) fights the touched NPC (or a pre-set
  party: pstat 0xFA = 1, 0xFB-0xFD = up to 3 enemies with their own stats); a win continues the script, a loss
  drops it and runs the lost-life scene (back to Jijimon's house), a flee warps back (trigger 1 blocks fleeing).
  Enemies are the screen's NPC records (at most 8 per screen, 5 models). New species as NPCs need more than the
  192 KB heap (Keramon 130 KB, Infermon 266 KB): an NPC version of model_room.c first.
- **Tower design:** a door in File City South -> one floor per visit (the first uncleared floor's opponent), a win
  sets trigger 790 + N - 1 (one-way, so it can't count twice); a loss is the game's own. Floors 9-10 in a second map
  file (8 NPC records per screen).
- **Crater looks:** one map + background file per look (none / 1-3 / 4-7 / 8-9 / 10 wins), picked at map load by a
  small map.c patch (`{screen, trigger, file}` table, latched for the background re-reads after battles); g9 variants
  in the registry. Talking: rim cells valued 90 run a section with SELECT "Yes|No" and WARP_TO the final area.
- **Visions [V for the hooks]:** routine 10 of `callDigimonRoutine` (partner.c:1196) starts a real evolution to pstat
  0xFE's type; recommended: a "vision" routine that swaps the partner for the "from" Digimon, plays the real EVL scene
  to the "to" Digimon with `EVL_applyEvolution` skipping stats / techs / raised flags / Tamer level, then restores
  the real partner (model, stats, para, sounds) while the screen is black. Egg -> Tsumemon: a hidden egg stand-in
  type (nicer) or Tsumemon appearing under a white fade (simpler). `applyMMD` / `loadMMDAsync` are only ever called
  for the partner (3): the NPC split-file path is dead.

### 30.7 Parallel disc builds: a lock (2026-10-18)
- g3_build.py patches the shared work/dw1 tree in place and writes shared work/out/mods/* and one mwcc build folder,
  so two builds at once broke each other (found by the final-area agent: a failed build also left the tree patched
  and the next one died in dw1_mmd.load_types). g3_build now takes a lock folder (work/out/.g3_build.lock, owner.txt
  says who), waits while another build holds it, and always restores src/include/text when it ends or fails. The
  native build stages from `git archive HEAD` and each disc's own saved ELF; it now reads the committed map.c too.
- In-progress patches stay opt-in until verified: the G11 vision patch only applies with `--vision` (its first
  version broke every build: a function without a prototype, mwcc runs with -requireprotos).

### 30.8 Crater art v2 (drafts, after the user's feedback) [agent; images checked by me]
- work/out/scorched_draft/stages_v2 (0_stages_sheet.png, 0_ingame_sheet.png; scripts in scripts_v2, run from the
  repo root with -P -E): 1 win: Great Canyon cracks (screen 41's fissure loop, screen 38's long fissure as four arms)
  warped onto File City South's grass through both screens' cameras; 4 wins: 15 turf slabs buckling up (about 660
  units across) whose tops show the screen's own grass from where they lay, soil sides, faint green from the hollow,
  yellow grass; 8 wins: crater radius 650 whose floor is Mt. Infinity's circuit maze (21 cube tops straightened from
  screen 212, 12 tiled with turns and flips), Great Canyon rock walls (screen 43), dry grass; 10 wins: radius 1000,
  brighter maze, ground charred darker. Not yet fitted to the screen's 256 colours.

### 30.9 Type 205 "DigiEgg" (stem DEGG): the crater visions' egg [agent; shatter frames checked by me]
- work/tools/dw1_species_egg.py: TAMA.TMD's secret egg (egg 3's prims, TAMA.TIM row 499's palette) as six shell parts
  on an 8-bone skeleton (bone 1 the centre, without an object; parts 49-69 units from it, so EVL_renderSparkStreak's
  division by the squared distance never meets zero), Botamon's 47 animation slots with their stream structure (slot
  0 rocks, 0xC shakes, 1 trembles), rows from Botamon. build_species_batch.py "tama_egg"; species.json "hidden": true
  keeps it out of the evolution items (g3_patch_sources.py, items.lua), it is not in g4_proposal.json (no paths, no
  chart box), getFreshEvolutionTarget returns -1 for hidden types (g10_line_patch_sources.py), not a hatchling or an
  enemy. Verified on g11_egg: evolving into 205 and from 205 into Tsumemon (the six parts shatter one by one, purple
  shards; Tsumemon forms), the egg does not grow at the hour, Tsumemon -> Keramon and the secret-egg hatch unchanged.
  With it, the game has 206 types (the next g3_wipe build too).

### 30.10 Battle tower, the five looks, the crater rim (disc g11_tower) [agent; screenshots checked by me]
- **Looks:** a map.c table `{screen, trigger, file}` (g9_patch_sources.py from the manifest): 239 shows FCSOUTH4 /
  3 / 2 / 1 when trigger 799 / 797 / 793 / 790 is set (first match), else FCSOUTH. `loadMap` picks and remembers the
  file; `readMapTFS` reads the remembered one, so the picture re-read after a battle, an evolution or a menu matches
  the loaded map. Registry: a screen's `"variants": [{"trigger", "file", "recipe" | "map"}]` (same image counts and
  flags as the screen); recipes work/maps/fc_south_look1-4.json (`"extends"` the base recipe plus a `"look"`:
  palette tints by colour class and a placeholder crater: cracks, buckled ground or a circuit floor; inside blocked,
  rim cells valued 90). The art is placeholder until the real stages (§30.8) are fitted in.
- **Tower:** screen 241 BTOWER ("Battle Tower"), a copy of MGEN04 (Mt. Infinity); its door is step-on 53 on File City
  South's lower-left manhole (arrival 2), its pad (52) leads back. Guardromon (NPC slot 0, talk 5) shows the floors
  cleared and a paged menu (4 lines a page: Floor 1-3 / More floors ... Floor 10 / Floors 1 to 3 / Leave; it opens
  on the page of the next floor); a sealed floor says so; an open one asks Fight! / Not yet; the fight is Native
  Forest's Goburimon record (slot 1) as a story battle without fleeing. A first win sets trigger 790 + N - 1 and pays
  N x 100 Bits; a loss is DW1's own (a life, Jijimon's house). Script work/maps/TOWER.dws; pstats 0xD8 / 0xD9 hold the
  chosen floor and the count (recomputed, not saved). `"battle_party_reset": true` (registry): a lost or fled story
  battle clears pstat 0xFA (a game-wide fix: the pre-set party otherwise stuck for the next battle).
- **Crater rim:** FCS01.dws section 90 counts the wins into 0xD9, calls `@vision` (the hook for Digimon routine 11),
  then one text per look; at 10 wins "Enter?" Yes / No; Yes warps to a placeholder (screen 240) until the final area
  is merged. **Test menu:** World page, "Tower floors cleared N" (Left / Right, Shift x10) sets 790.. in order.
- Script ids moved: 224 BTOWER, 225 Jijimon's house, 226-229 the shop's customers (§27.6 lists the old ids).

### 30.11 Crater visions: G11 (work/tools/g11_vision_patch_sources.py) [agent; sheets checked by me]
- Digimon routine 11 (partner.c `callDigimonRoutine` case 11): T from pstat 0xFE, F from a table (202<-201, 203<-202,
  204<-203, 201<-205 once species.json has type 205). `dw12VisionStart` saves PARTNER_ENTITY (stats, moves,
  learnedMoves with unk1/unk2, name, lives, flags), PARTNER_PARA, place and rotation, HAS_USED_EVOITEM, the immortal
  hour, STOP_DISTANCE_TIMER, EVOLUTION_TARGET, T's raised trigger and the model's useCount; loads F into the partner
  slot on the tile in pstats 0xF7 / 0xF8 (0xFF: where the partner stands) and starts the evolution there (no walk to
  the Tamer). evl.c `EVL_applyEvolution` only swaps the model in a vision; at scene state 3 (still dark)
  `dw12VisionRestore` puts back the real model, texture, values and sound banks 3 / 4; `initializePartner` clears the
  flag. EVL_REL.BIN 0x9124 B (19 sectors, as retail).
- Verified (g11_vision, hidden runs; test hook `--vision N:TYPE[:TX:TZ]` with [vstate] / [vdiff] snapshots of the
  partner, PARA, model and VRAM checksums, all 800 triggers and the sound banks): all four tiers (egg -> Tsumemon too)
  restore with 0 differences; at the end only the place differs by the closing animation's root motion (66 units for
  type 36, as after a real evolution; 0 for Infermon); Infermon's 31-bone shatter; normal evolutions unchanged, also
  after a vision; the real crater script path.
- In every build since it was verified (the crater calls it; without it the script would wait forever).
- **Crater script** (FCS01.dws `@vision`): tier from the floors cleared; each tier plays by itself the first time
  (triggers 780-783 = seen), later tiers 1-3 ask "Look into the green light again?", tier 4 goes on to "Enter?"; a
  white fade hides the stand-in appearing.

### 30.12 The final area: two DW2 rooms as DW1 screens, Diaboromon as the boss, a bigger NPC heap (disc g11_final)
[agent; route and battle screenshots checked by me]
- `dw2_room.py export <map> <out>`: a dw1_map folder from a DW2 city room (one 256-colour palette by weighted
  k-means, black as 0x8000; camera from `dw1_setup()`, projection 720; lights from an indoor retail screen (208
  ROOM13); collision 3 x 3 per DW2 cell, `--exit K=SCREEN:EXIT`, `--cells`; arrivals from DW2's starts; every export
  round-trips through encode / decode). Map 28 -> SERVER1 ("Server Room", screen 242): 935 colours -> 256, mean error
  2.3 / 255. `dw2_room.py arena <out> --boss 204`: D77 through a DW1 camera -> DATAARENA ("Data Arena", screen 243),
  1280-unit tiles = 200 DW1 units, Diaboromon in NPC slot 0 (stats after MGEN99's Machinedramon, weaker: HP/MP 2500,
  Off 250, Def 200, Spd 180, Brn 200, techs 46-49). Scripts work/maps/SERVER1.dws (X at the dome: "Step inside / Not
  now" -> 243:0), DATAARENA.dws (talk: battle without fleeing; a win sets trigger 789 and he is gone). Registry
  fragment: work/maps/final_area_fragment.json (merged into the main registry by the coordinator).
- **NPC heap (work/native/sdk/libapi.c):** malloc3 uses the PS1 heap first (0x2A190 B), then a 4 MB native overflow
  room (VirtualAlloc'd at 0x81000000, just above the 16 MB window, else anywhere): its users (model.c MMD / TMD files,
  bone data, std_setup.c's arena model, the texture staging buffer) never put a block into a 24-bit GPU link or the
  sound library; LoadImage takes pointers above 8 MB as they are [agent checked the code]. Verified: Infermon
  (266 KB) and Diaboromon on one screen, both drawn, one battle to the end. Diaboromon alone fits the PS1 heap there.
- Open: the way back lands on File City South's arrival 0, not at the rim (needs a new arrival); the arena's falling
  data is static; no HD tiles for the new screens; SERVER1's in-front pieces and cycling monitors are not ported.
- Found on the way: a .MAP size change changes the code patch too (sizes are compiled into the file table), so the
  native exe must be rebuilt (correcting §27.3).

### 30.13 The crater looks with their real art; everything merged: test disc g11_test (2026-10-18)
- **Looks 1-4 [agent; screenshots checked by me]:** the v2 stage art is now reproducible from the repo:
  work/tools/fcs_looks/ (`python -P -E work/tools/fcs_looks/make.py`, about 80 s, before g3_build: it decodes retail
  screens 38, 41, 43, 212 into work/out/fcs_looks/src and writes work/out/fcs_looks/look1-4). fit.py: each pixel's
  dusk / night colour from the base screen's own dusk/day and night/day ratios there (the glow kept), a palette by
  weighted k-means over day + dusk + night, Bayer dither only on smooth new surfaces (0 / 13 / 67 / 55 pixels); mean
  error 0.04-2.4 / 255. Collision: the base's, plus blocked cells inside the crater or slabs and walkable rim cells
  (90) within 3.2 cells (look 1: a 400-unit disc of 90 on the crack centre); every arrival and door reachable.
  `map_kitbash.apply_art` lays the art over the base screen (refuses art made from another base picture).
- **Merged:** the final area (242 SERVER1, 243 DATAARENA) is in work/maps/file_city_south.json; File City South has
  arrival 3 at the crater's near rim (picture 380, 470, facing the crater; walkable in every look), where SERVER1's
  stairs lead (re-exported with `--exit 0=239:3`); FCS01.dws `@enter` warps to 242:0.
- **g11_test** (disc 0 problems, exe imports KERNEL32 / msvcrt / SDL3 / USER32 only), play with
  work/tools/play_g11_test.bat (saves: a copy of the g10_test save). Verified route (hidden run): 10 floors by the test
  menu, arrival 3 at the rim, X on the rim: the Infermon -> Diaboromon vision, "The rift is wide open...", Enter? Yes ->
  the Server Room, its stairs -> back at the rim.
- Known: Jijimon's post-game spot is on look 4's far rim; the "division by zero" log line in every vision is the
  retail spark-streak code; Infermon's vision passes the PS1's 0x14000 packet bytes once (native room is 0x60000);
  no HD tiles for the new screens; the tower door is a manhole placeholder; the g10_test save may still carry the
  old triggers 500-504 (shop items 116-120 for sale).

### 30.14 After the user's playtest: crack from the start, auto vision, flash into the scene, zoom (2026-10-18)
The user: the crack should be there from the beginning; the area to talk to it should be bigger; it should play
egg -> Tsumemon by itself; no partner turning into the egg, no bubble: "Just flash, 3d scene, done"; the camera "a
little higher up so we can see more of the map ... just a little bit"; look 4's floor from screen 83.
- **Crack from the start [verified, hidden run]:** work/maps/file_city_south.json: screen 239's recipe is
  fc_south_look1.json (its own map file FCSOUTH), variant 790 dropped (variants 793 / 797 / 799 stay); FCS01.dws
  `@tier` (new) gives tier 1 (egg -> Tsumemon) for 0-3 wins. Test menu: "look 1: cracks" from 0 floors.
- **Talk area [verified]:** look 1's press-X rim (90) is every walkable cell within 1.5 cells of a cell its cracks run
  through (stages.py `crack_cells`, changed > 0.25) plus the 400-unit disc: 156 cells (was the disc alone, about
  50 by its area); looks 2-4: 4 cells around the crater (was 3.2).
- **Auto vision [verified]:** fcs_looks/make.py adds a step-on ring (60) up to 2 cells outside the rim on walkable
  cells (look.json "ring"; map_kitbash.apply_art lays it); FCS01.dws section 60 (it runs every frame the Tamer
  stands there): if the tier's vision (triggers 780-783) is not seen, `JUMP_TO @crater` (section 90's body: the
  vision, then the crater's text, at 10 wins "Enter?"), else END. Runs: 0 wins, walking down from arrival 0: section
  60 at VBlank 1593, egg -> Tsumemon, "Cracks run through the ground...", crossing the ring again does nothing; X on
  the rim asks "Look into the green light again?". 10 wins: Infermon -> Diaboromon, "The rift is wide open...",
  "Enter?" Yes / No. Arrivals 0-3 are on no ring cell in any look (make.py prints it).
- **Flash -> 3D scene [verified, screenshots]:** g11_vision_patch_sources.py: main/evl.c tickEvoSequenceLoading
  skips the "!" bubble, animation 1 and both 55-frame waits for a vision (starts the scene once the overlay is
  loaded, after 8 frames); evl.c state 0 does its 32-frame field fade at once behind the white (both Digimon
  palette banks) and state 0 -> 1 calls fadeFromWhite(16) (decl. added); FCS01.dws `@vision_play`: FADEOUT_HUD 0
  (`BYTES 27 00`, as retail closes a box after a choice: the "again?" box stayed over the scene), a 10-frame fade to
  white, DELAY 12, no fade back (the scene does it). White lasts about 1 s (VBlank 1620-1680), then the scene from
  black; the stand-in is never seen in the field.
- **Zoom 0.85 [verified in hidden runs: the screen draws at 640 x 512; on the rim cells the Tamer stands on the
  cracks in the picture]:** a pre-drawn picture can't change its camera angle, so make.py `zoom_screen` shrinks the base picture about its centre (the camera's axis:
  dw1_map.camera_matrix's w2, h2; setupMap's cameraX / Y use width * 128 / 2) and the projection distance with it
  (loadMapSetup: GsSetProjection(VIEWPORT_DISTANCE); bubbles, effects and sprites scale by VIEWPORT_DISTANCE; EVL
  saves and restores it): 1813 -> 1541, 768 x 640 -> 640 x 512 (6 x 5 -> 5 x 4 tiles; about 6 px at the sides and
  16 px at the top / bottom are cut). Colours: each palette's picture resampled (cubic, slight blur), then per pixel
  the nearest used index over day / dusk / night together; the palettes stay. The look's setup brings projection,
  width, height, tiles and the TFS tile words (setupMap skips those words); look.json "base" is still the unzoomed
  base's hash. Stage boxes in picture pixels go through common.pic_box. Collision, exits, NPCs are world positions.
- **Look 4's stone at dusk [verified, pictures]:** fit.targets took each pixel's dusk / night from the lawn's
  palette ratio there (dusk 1.07 / 0.75 / 1.00: grey stone turned magenta); the stone floor now takes the base's
  grey paving's (1.06 / 0.76 / 0.85; night 0.44 / 0.48 / 0.50) through `regrade`.
- Rebuilt: make.py (all four looks), g11_test (disc 0 problems; exe imports KERNEL32 / msvcrt / SDL3 / USER32).
- Not checked: how the zoom feels to play (only hidden runs); the top path's trigger (51) now sits at the
  picture's top edge.

### 30.15 Zoom 0.75 with quilted edges, a purple last stage, shorter cracks, a quilted stone floor (2026-10-18)
The user: the camera still "too low. A bit higher"; the final stage "deep purple instead"; the cracks on 3 and 4 "go
out a bit much"; look 4's floor has "some weird wavy effect"; and wanted looks 3 and 4 shown again ("doesn't really
look that different").
- **Zoom 0.75 [verified, hidden runs at 0 / 8 / 10 wins: the screen draws, the Tamer stands on the ground]:** looks
  "zoom": 0.75, "tiles": [5, 4] (projection 1813 -> 1360; the picture 768 x 640 -> 576 x 480 inside 640 x 512, so
  32 px strips at the sides and 16 at the top / bottom are new). Nothing walkable projects within 200 px outside
  the old picture (checked), so the strips are only scenery. Mirroring the edge made kaleidoscopes and a mirrored
  "X" of the shed's roof; now fcs_looks/outpaint.py quilts them (Efros & Freeman, in palette indices): per strip,
  patches of the picture's own trees / ground, the pool by the kind of the edge beside it (trees beside trees: plain
  best matches picked flat grass there), best-4 by masked squared error, cut in along min-cost seams (across into the
  old edge, along into the patch before); beside the shed only trees, matched to the strip alone. The ground mask
  (ashfloor's lawn) goes along with the patches.
- **Deep purple last stage [verified, pictures]:** crater.render `green` / `board` / new `bounce_rgb` (the walls'
  light was hard-coded green); stage 4: tracks (150, 50, 235), board (14, 4, 24), bounce (95, 35, 140). FCS01.dws:
  "The rift is wide open. Purple light pours out of the deep." Looks 2 / 3 stay green.
- **Cracks [verified, pictures]:** stage 3 / 4 rim cracks at about 55% of their length (they reached 2 x R:
  1240-1520 for R 650, 1720-2060 for R 1000; scales 0.17-0.25 and 0.20-0.30 of the 1787-unit Great Canyon crack).
- **Stone floor [verified, pictures]:** the wave was ashfloor's mirrored tiling plus a quarter-turned copy blended by
  noise. Screen 83's floor is seen at the same scale as FCS shows it (0.4 source px per texture px both ways at
  PPU 0.25, so no stretching); ashfloor.synth now quilts a floor the size of the lawn's ground (80 px patches, 20
  overlap) from the floor's own unfilled pixels and their mirror images: picked among the 40 best by
  exp(-(e - e0) / 0.25 e0) / (1 + uses)^2, never from where a neighbour's patch came (a mirror image beside its
  original made butterflies), seams by outpaint.seam, softened 1 px. About 25 s.
- Comparison of looks 3 and 4 (day / dusk / night): work/out/fcs_looks/compare_3_4.png (game art: work/out only).
- **Look 2, the slab disc patched [verified, pictures]:** the user: "it still looks like a circle ... I also don't
  think there should be disconnected floating rocks. but there should be springs or green coming through". A first
  try (glowing cracks, five glowing springs with light columns, no slabs) the user called horrible: "same as before
  just patched" (their screenshot circled the slab disc). Now: the earlier look (stage 1's cracks at 1.25 x, the slab
  buckle in the middle) with plates.py's outline warped radially (`shape`: stages.lobes, 0.62 + a lobe of 0.5 along
  each crack arm and the loop's axis, a little wobble; the void bowl, skirt and the cracks' cut-out follow it), the
  middle wedges tilted 26-34 degrees (was 48-58) and lifted 5 (was 18), all at tilt 0.85, seams 11 (gap 12 -> 11 with
  the wedges' 1.4 x gone), void glow 1.5 (was 0.7): faint green in the seams. R0 300. Rim text back to "The ground
  has buckled. A faint green light shows through the cracks."
- **Not walking over the hole [verified, hidden runs at 10 wins]:** blocked now reaches past the hole's edge
  (stages.MARGIN: look 2 170, look 3 180, look 4 200 world units; crater_inside(R, margin)): look 2 64 cells, look 3
  218 (was 143), look 4 475 (was 353). From the top the Tamer stops on the stone above the far rim; from arrival 3
  he and Infermon stop at the near lip; X there: "The rift is wide open..." -> "Enter?". The talk band (90, 4 cells)
  and the auto ring (60, 2 cells) are measured from the blocked cells, so they moved out with them.
- **Look 4's lips [verified, pictures]:** crater.render passes `rim` to mesh; look 4 rim 0.21 R (was the default 0.13
  R): the near lip now hides the floor's near edge, the far rim stands in peaks.
- **Jijimon's post-game spot [verified, hidden run with trigger 50]:** the 8- and 10-win craters reached his spot
  (picture 384, 250: look 4 blocked, look 3 a rim cell); fc_south.json now puts him at picture 250, 190 (world
  -1071, 1216), clear on all four looks. Arrival 3 lies on look 3's ring (60), harmless: it is only used coming back
  from the Server Room, which needs 10 wins (look 4, where it is a rim cell).
- Rebuilt: make.py (all four looks, about 3 min now), g11_test disc (0 problems); the exe is unchanged (the code
  patch's hash is the same as in §30.14's build).

### 30.16 A real entrance: a path through the market's hedge (2026-10-18)
The user: "make an actual entrance to the new area in file city. Currently we run into a wall of trees". Exit 7 of
the 24 market versions (§27.4) was two invisible rows along the plaza's bottom edge, in front of the hedge.
- **The picture [verified, pictures and HD in game]:** work/tools/market_gate.py opens the hedge between the water-tap
  block and the arena's corner post (the arena stands in 12 versions; the gap had to fit left of it: picture x about
  300-390): a worn dirt path (180's own dirt at (552, 500)-(612, 536), grass by the manhole at (596, 562)-(656, 586),
  mixed by an ordered dither, grass tufts left in it), reaching up over the paving's edge and breaking up into specks
  there, the cut hedge ends ragged (value noise, 16 px), shaded (its shadow on the path, its cut leaves at 0.72).
  Composed once in the empty market's colours, then laid into every version in its own palettes (nearest used
  index over day / dusk / night), only where the version's picture is the empty market's within 40 per channel
  (the 184-203 palette set differs a little; a building in front, the arena post, stays).
- **Collision [verified, hidden runs]:** cells 45-48 of rows 84-86 opened; rows 85-86 are exit 7 (the g9 link's
  "cells"). Row 86 lies below the picture but has to be open: map_collision.c keeps an entity a body radius from a
  blocked cell (`checkMapCollisionX`: the edge at vz -/+ radius; the Tamer stopped 111 units short of row 85 while 86
  was wall). Arrival from File City South: picture (345, 592), facing up, at the path's top. Run: from the plaza down
  the path -> screen 239 at its arrival 0 (VBlank 1550 -> 1560).
- **Build:** g9_maps.py links take "art": a folder of per-screen edited pictures (s<n>/: dw1_map folder + gate.json
  with the retail picture's hash and the opened cells); the screen's .TFS is then replaced too (24 more files in
  DW12MAP.BIN: 20.9 MB now) and its file table row repointed (the exe was rebuilt once for that).
- **HD tiles [verified, in game at 3x]:** one tile per version changed (cell 26, the bottom row's third), five
  different ones. hd_tiles.py `extract --g9 DIR` reads a map's replaced files from the mod's container, `merge` adds
  a small pack's new tiles to the full pack (keeps the index's overlay lines); the 24 backgrounds went through the
  same steps as the full pack (RealESRGAN_x4plus on the GPU, `grain --amount 0.7 --restore 1.5`, pack at 4x): 5 new
  tiles in work/out/hd/pack (its index before: work/out/hd/pack_index_backup_20261018.txt; a first try's 5 tiles
  were taken out again when the path changed).
- Known: the camera can't scroll below the picture, so the path shows only in the bottom ~45 px of the screen.
- **The user's playtest: "I can walk there but the path isn't visible" [verified in the code and in game]:** the
  market's hedge is drawn twice: in the background and again as overlay pieces in front of the characters (the
  map's objects: 8-bit cut-outs in the map palette, at the very pixels of the background they copy; checked: all 12
  pieces over the gap equal the background there, each drawn by one instance). The game (and my test shots, which
  only looked at the background) showed the old hedge on top. market_gate.py `cut_overlays` now makes those texels
  transparent (index 0, 0x0000 in every palette) over the opened ground and gives the kept, shaded hedge ends their
  new index; the version's map images (the TIMs in the .MAP) go into its folder and g9_maps.py uses them when
  gate.json says "images". 1,234-4,159 texels a version. A frame number past the sprite list (one instance's
  animation table) is skipped. The edge test ("same as the empty market") counts the picture's border as same now
  (the bottom 2 rows were left out).
- **Wider:** collision columns 44-48 (was 45-48), exit 7 over 44-48 of rows 85-86 (10 cells); the picture follows
  (to the water-tap block on the left).
- **File City South's top narrowed to match (the user: "a bit tighter on the top, as to match the path"):**
  fc_south.json pastes the market's top-left trees (180: (0, 0, 190, 125), trees only, outlined) down the top's left
  side and a smaller clump on its right, leaving an opening over collision cells 44-50 (was 30-57); a worn dirt path
  (the market's dirt patch at (596, 432), dirt-coloured pixels only, so grass shows in tufts) runs down from it;
  step-on 51 over the opening only (picture (323, 14, 68, 12)), arrival 0 on the path at (357, 95). The four crater
  looks were made again (their base picture changed). Hidden runs: market path -> 239 arrival 0; 239 walking up ->
  market 181 at the path's top, walking into the plaza.
- HD: the path now touches two tiles in some versions: 8 new tiles in the pack (the 5 of the first version taken
  out; index before both: work/out/hd/pack_index_backup_20261018.txt). The cut overlay pieces have new texel
  hashes, so the HD piece pack doesn't find them; being cut-outs of the background they take the upscaled tile's
  colours under them (gpu_hd.c's cut-out test), as before.
- **2026-10-19, the user: "remove the building top right for now ... make the entrance path in the market even
  wider. Maybe remove the metal box?" [verified, HD in game]:**
  - The shed is out of File City South: fc_south.json keeps its import, wall, floor and door trigger (52) under
    "removed_for_now" (map_kitbash ignores the key); two pastes of the market's trees (180's top right as it is,
    its top left mirrored) close that corner, so the top stays one narrow path. Triceramon's shop (screen 240) and
    FCS01.dws section 52 stay, unreachable; arrival 1 (its door) is unused.
  - The market's water-tap block (a low concrete slab with two pipes, picture x ~145-305, drawn in the background
    and as 6 overlay pieces, the same in all 24 versions; its top was walkable, row 84 below it wall) is gone: the
    opening runs from the bottom-left hedge to the arena's post, collision columns 36-48 (13 cells; was 5), up to
    the slab's top (y 556) left of x 312 and to the hedge line right of it, its top edge undulating. Cells opened:
    the blocked ones of rows 80-86 in those columns whose centre is on the new ground (26 + below-picture ones; the
    tests' "edit" decides per version), exit 7 over 36-48 of rows 85-86, arrival from File City South at picture
    (300, 590). The slab's area is edited in every version regardless of the "same as the empty market" test (its
    dark pipes differ by more than 40 between the palette sets).
  - The dirt: `bombed` lays the source in irregular cells (jittered grid, each a crop at a random offset, not
    mirrored): the mirrored tiling made diamonds across the wider path. The path is 62 % of the opening (grass
    shoulders), its edges meander (noise 16 px).
  - The crater looks were made again (base picture changed); HD: the old 8 path tiles out, 7 new in.
- **The user's screenshots (2026-10-19), two flaws [verified]:**
  - Market: a grey notch beside the path's right shoulder (picture ~372-384, 598-616). The old hedge had hidden
    bare paving / dirt there; the opening's edge left a strip of it between the new grass and the lawn. Now bare
    ground (paving, dirt, shade colours) up to BARE = 14 px beside the opening and below the paving's edge joins
    the opening (`compose`; gap_shape also returns its per-column top).
  - File City South at the top right: a band of mixed ground and grass along the picture's top edge, above the
    trees. The zoomed looks pad the picture by copying what its edge shows (outpaint.py quilts from the edge's
    kind of ground), and the trees pasted in from 180's top right were only ~60 % tree colours on the top rows (and
    their feathered outlines started on row 0). Now 180's densest trees (its bottom-left hedge mass, (0, 384), 95 %
    tree colours) twice, the second mirrored, and every top paste's outline starts above the picture (y -12), so
    rows 0-6 are 80-100 % trees except over the path.

### 30.17 A vision leaves the field as it was at the flash (2026-10-19)
The user: after a vision from walking onto the cracks, the partner did its emote and a 1-2 s "mini cutscene" showed
the Tamer looking at the partner; "the positioning and rotations of everything [should] be exactly like when the
flash occurred".
- **Causes [verified in the decomp and a hidden run]:** (1) nothing stopped the Tamer during the flash: the ring
  fired at VBlank 1560, the flash began at 1563, but the Tamer walked on (held Down) about 400 units, until
  CALL_DIGIMON_ROUTINE 0x0B at 1599 paused the game (the op calls scriptPauseGame: Tamer state 6, partner 11,
  camera follow off). (2) partnerTickEvolving's first step turns the Tamer to the partner
  (entityLookAtLocation), and nothing turned him back (rotation 0 -> 2066). (3) The scene's state 3 shows the field
  and starts the partner's "evolved" animation 0xB; state 4 waits for its end (VBlank 2600 -> 2692).
- **Fix (g11_vision_patch_sources.py, FCS01.dws):** a new Digimon routine 12, `dw12VisionHold`, called first thing
  in `@vision_play` (before the flash): the op pauses the game at once, so the Tamer and the partner stop where
  they are; it notes the Tamer's location and rotation (DW12_VISION_HELD). dw12VisionRestore (scene state 3) puts
  the Tamer back there, facing the same way, idle, and the partner (already put back at its own saved place and
  facing) idle; in a vision the scene skips animation 0xB and ends at state 4 at once. The held flag is cleared on
  a refused vision, at the vision's end and in initializePartner. The camera was already the field's own (EVL
  saves GS_VIEWPOINT, drawing offsets and projection at state 0 and restores them at state 3).
- **Runs [verified]:** ring at 7 wins, holding Down: the Tamer stops at (-234, 128) facing 0 at VBlank 1560
  (partner stopped too), the scene, and at 2608 both stand as at 1560 (screenshots match), the crack's text at
  2628, control back after closing it. Press X -> "again?" -> Yes: the hold after the choice, facing 0 before and
  after. Exe rebuilt (imports KERNEL32 / msvcrt / SDL3 / USER32).

### 30.18 The Battle Tower's outside (2026-10-19)
- **Drafts** (work/tools/fcs_looks/tower_drafts.py, out: work/out/tower_drafts): simple 3D towers rendered through
  File City South's camera and sun into the top-right corner (A data monolith, B stone ruin, C steel scaffold, D
  pagoda, E colosseum stack, F antenna spire; G the user's mix of C and F, "darker, almost black, and bigger"; H after
  "It's not ominous enough": a solid near-black spire stepping in as it rises out of the picture, scaffolding on one
  side, antenna spikes with beacons, dishes, slit windows, a lit doorway, cables to the crater, the meadow drained
  around it). The view looks down at ~37 degrees, so a tower shows its roof and one face; standing at the top edge
  it runs out of the picture (at picture y ~128 about 1,500 units of height show).
- **Chosen: H**, then "remove the wires, make the lights green and then purple once the rift is purple", "grow by 25 %
  in width" and "rotate 30 degrees clockwise". fcs_looks/tower.py draws it into every crater look (make.py, after the
  stage): lights green in looks 1-3, purple (150, 50, 235: the rift's) in look 4; emissive, so they stay lit at dusk
  and night (fit.py keeps emissive light). Widened 1.25 across (heights kept); turned 30 degrees clockwise seen from
  above (verified: its axes e / n project to picture right / down before the turn), so the door faces down-left.
  The meadow within ~2,700 units is drained (desaturated, darker, scorch patches), with the tower's sky occlusion
  and shadow on it.
- **Walk grid:** blocked: the plinth (1,875 x 1,750) and the scaffold's footprint, and every cell whose centre the
  tower hides in the picture (a character there would be drawn over it: pre-drawn art has no depth); the door: 9
  step-on cells (53) just in front of the plinth before the door; arrival 2 (from the tower's pad) 450 units out,
  facing out of the door (rotation 341). They travel in look.json ("cells", "arrivals"), which
  map_kitbash.apply_art now writes; fc_south.json lost the manhole's 53 trigger (the manhole is only art again).
- **Runs [verified, hidden, 2x]:** from arrival 2 onto the door -> BTOWER (241); its pad (52) -> back at arrival 2,
  no re-trigger, facing down-left, free to walk. Disc rebuilt (0 problems); the exe unchanged.
- Known: arrival 1 (the shed's door, unused) is inside the tower's blocked cells; the tower has no HD tiles (File
  City South has none).
- **"even wider. 20 % more to the left growth":** WIDEN 1.25 -> 1.5, and the footprint centre moved 21.9 px left
  (SPOT 492 -> 470.1) so the plinth's right edge stays (picture x 601.6; its left edge 380 -> 335). 337 blocked
  cells, 10 door cells; arrival 2 now (908, 524). The path from the market (51) and arrival 0 stay clear. Look 2's
  vision ring reached arrival 2 (coming out of the tower would have started a vision): make.py now clears rim (90)
  and ring (60) cells within 3 cells of arrival 2 and next to the door cells. Runs [verified]: from arrival 0 down
  and onto the door -> 241; its pad -> back at 239.
- **A ramp into the doorway; the crater moved left (the user: "move the crack and the hole a little to the left to
  make space for a ramp into the doorway"):** common.CX -29 -> -629 (world -x is picture-left: ~63 px); every stage
  follows the centre (cracks, slabs, craters, rim cracks, blocked / rim / ring cells); the stage 1 / 2 crack decal boxes
  were widened leftwards; fc_south.json arrival 3 (the crater's near rim, from the Server Room) moved with it (picture
  380 -> 288). tower.py `ramp`: a dark grated slope 640 wide from the plinth's front edge (90 high) 600 out on the
  door's axis, lit strips along its edges and across the plinth to the door (the light colour: green / purple).
  Walk grid: the corridor (ramp and the plinth before the door, 300 wide on each side of the axis) is walkable and
  exempt from the "hidden" blocking; its top 190 units before the door are the door cells (53); arrival 2 at the
  ramp's foot + 220. Runs [verified, 2x]: from the meadow (vision 780 seen) onto the ramp and into the tower (241);
  out by the pad -> arrival 2 at the ramp's foot. A straight-line test walk into the plinth's side stops there (the
  ramp is the way up).
- **"a little bit more to the left":** CX -629 -> -929 (300 more); crack boxes widened again; arrival 3 picture 288
  -> 242 (world -925, -2137). Jijimon (-1071, 1216), arrivals 0 / 2 stay free.

### 30.19 The vision only when you touch the crack or the crater's wall (2026-10-19)
The user: "the evolution cutscene should only play if you actually touch the crack or the wall". Before, a 2-cell
step-on band (60) outside the press-X band started it.
- **Touch cells (60) [verified]:** make.py: the cells the cracks themselves run through (stages 1 / 2: `touch`,
  crack_cells of the crack gap > 0.5) and the walkable cells within 1.5 cells of a crater's blocked cells (looks 2-4:
  the first band against the edge); the press-X rim (90) is the band around them (rim minus touch). Counts: looks 1-4
  57 / 70 / 72 / 111 touch, 98 / 110 / 172 / 212 rim.
- **X on a touch cell talks [verified]:** a step-on cell runs its section every frame, and press-X cells are other
  values, so a cell can't be both; g11_vision_patch_sources.py patches tamer.c checkMapInteraction: in screen 239,
  on a value-60 cell, the frame X is pressed runs section 90 (the crater's talk) instead of 60. Section 60 itself is
  unchanged (unseen tier: the vision, then the text; seen: nothing).
- Runs (look 1, 0 wins): holding Down from arrival 0 stopping on the press-X cell beside the crack (-234, -22): no
  script runs; walking on onto the crack (-234, -122): the vision starts (hold, routine 12); with 780 set, X on the
  crack: "Look into the green light again?". Exe rebuilt (imports KERNEL32 / msvcrt / SDL3 / USER32).
- **Legs over the far rim (the user's screenshot: Infermon's legs over the edge) [verified, 2x in game at dusk]:**
  the game keeps a Digimon's centre its collision radius from a blocked cell (map_collision.c), and the species
  builder sets the radius to 0.6 x the model's reach (Infermon 261 of ~435), so a spider's legs reach past it; on
  the far rim they reach towards the camera and are drawn over the hole (pre-drawn art has no depth). stages.py
  `far_margin`: the blocked margin grows by FAR_EXTRA 300 x (0.5 + 0.5 x cos of the direction against the view,
  world +z): +300 on the far side, +150 at the sides, +0 on the near side (there the hole is behind the
  characters). Looks 2-4 blocked 429 / 619 / 891 cells (were 375 / 529 / 783); the touch and press-X bands moved
  out with the edge. Runs: Infermon along the far rim, the sides and the near rim at 10 wins: its legs stay off the
  hole. Not changed: Infermon's own radius (it is also its battle and NPC spacing).

### 30.20 The Battle Tower inside: the steel arena, WaruMonzaemon, 1v1 / 1v2 / 1v3 floors (2026-10-20)
The user: not "a Guardromon in [a] Mount Infinity background"; "the same scenes as the arena"; explore 1v2 and 1v3;
then picked the steel ring (File City's arena) and WaruMonzaemon as the host.
- **Two engines [verified in the decomp]:** tournaments run in the STD overlay (std_setup.c STD_tournamentMain:
  arena 1 = B_TOGI when CURRENT_SCREEN is 0x6A Beetleland, else 0 = T_TOGI; STD_combatMain(entity, other): one on one,
  bracket, VS phase, win / lose scenes). Field battles (btl.c handleBattleStart) take up to three opponents: a wild
  battle pulls in nearby on-screen NPCs (count < 3), a set party reads pstats 0xFB-0xFD (pstat 0xFA = 1; other
  visible NPCs get flee bubbles). Targets are the AI's (BTL_getNearestEnemy / BTL_getWeakestEnemy, retarget after a
  hit): no manual targeting. So the tower is a field screen dressed as the arena.
- **The arena art:** work/tools/arena_stage.py renders STDDAT X_TOGI.TMD with X_TOGI.TIM as the STD overlay loads them
  (STD_ARENA_COUNTS {models {3, 4}, TIMs {4, 1}}: each TIM to its own VRAM rect; objects at the origin): TMD prims
  flat / gouraud textured tris and quads, lit or not (their own word layouts), page / CLUT from TSB / CBA, 4 / 8-bit,
  texel 0 see-through, back faces culled (front = positive screen winding, checked by eye: the far walls show),
  semi-transparent prims blended by the TSB's mode (the spotlight cones add). T_TOGI: a steel floor at y = 0 out to
  r 3120 (ring step, riveted outer ring), ground at y 400 beyond, a chain-link fence, stands with a crowd, spotlights
  on poles; B_TOGI: a tree stump with rings, a cracked inner ring, a lighting rig. Previews:
  work/out/tower_research/arenas.png.
- **BTOWER (screen 241) [verified, 2x hidden runs]:** work/tools/tower_arena.py: T_TOGI through a field camera (pitch
  36, distance 15000, projection 1360: characters at about File City South's scale), 640 x 512, one 256-colour
  palette (dw2_room.quantise), lights of FACT11B (220, plain grey), indoor; walkable within r 2800 (2460 cells), the
  pad (52, 12 cells) at the near edge's middle (0, -2550), arrival 0 at (0, -2150) facing up (from the tower's door,
  and after a win), arrival 1 at (0, -900) facing up (a fight's start). Registry: screen 241 "map" (the folder) with
  "npcs" (g9_maps now copies NPC records for "map" screens too): slot 0 WaruMonzaemon (Toy Town's, screen 151 slot 0;
  talk 5) at (0, 2000) under the far spotlight; slot 1 Goburimon (Native Forest's, 400 HP; talk 6) at (0, 900);
  slots 2 / 3 Goburimon (Drill Tunnel's, 600 HP; talks 7 / 8) at (-/+700, 650); slot 4 Ogremon (the enemy Ogremon,
  type 154, Drill Tunnel's, 3600 HP; talk 9) at (0, 1050).
- **TOWER.dws:** the map head places the host always, and with pstat 0xD7 = 1 the chosen floor's (0xD8) opponents:
  1-3 slot 1; 4-6 slots 2, 3; 7-9 slots 1-3; 10 Ogremon and slots 2, 3. Choosing a floor (WaruMonzaemon's menu, as
  before: pages, sealed floors, "Floor N: one / two / three Goburimon at once! Ready?", "The top floor: Ogremon and
  his two Goburimon!") sets 0xD7 = 1 and WARP_TOs arrival 1; section 0xFE (DW1 runs it after a script's warp:
  returnFromScriptFile) clears 0xD7, sets the party (0xFB-0xFD = the talk ids), "Floor N! Fight!", trigger 1 (no
  fleeing), START_BATTLE; a win sets the floor's trigger and pays N x 100 Bits the first time, then WARP_TO arrival 0
  (the ring empty again); a loss is DW1's (a life, Jijimon's house). Pad 52: walk onto it, back to File City South
  arrival 2.
- **Runs:** floor 1 (1v1): win, trigger 790, "Floor 1 cleared!", "Got 100 Bits!", the room reset; floor 7 (1v3):
  three Goburimon in the ring, a three-enemy battle (won at about VBlank 12000 without commands); floor 10: Ogremon
  and two Goburimon, lost (Infermon 1501 HP without commands); the full menu path (talk, floors cleared 3 -> page 2,
  Floor 4, Fight!) -> "Floor 4! Fight!" -> a two-enemy battle. Disc 0 problems; exe rebuilt (the file table rows
  moved), imports KERNEL32 / msvcrt / SDL3 / USER32.
- Placeholders: the music (Mt. Infinity's 0x1B), opponents (Goburimon, Ogremon at floor 10), rewards; no HD tiles
  for BTOWER; the pad has no art of its own (the ring's edge).
- **The user's line-ups (2026-10-20):** floors 1-2 two Champions, 3-4 three Champions, 5-6 one Ultimate, 7-8 two
  Ultimates, 9 three Ultimates, 10 Machinedramon + Piximon + Megadramon. work/maps/tower_floors.json (each foe: a
  retail enemy record, screen + slot, its stats / techniques / charge mode, "set" overrides) -> work/tools/
  tower_floors.py writes the registry (screen 241: host only; variants BTOWERA-D: the same arena folder with the
  host and the floors' records, picked by triggers 775-778) and TOWER.dws's generated block (map head placement per
  floor, the party per floor, the host's intro per floor, the floor's version trigger before the warp,
  @clear_versions). Why versions: a screen holds 8 NPC records and SET_DIGIMON needs the slot's record to have that
  type (scriptSetDigimon: MAP_DIGIMON_TABLE[slot].typeId), so 19 different foes need several record sets; the
  variant mechanism (§30.10) already swaps a screen's .MAP (and its NPC records) by trigger at load.
  1 Greymon (TWNA02 4) + Garurumon (FRZL08 0); 2 Airdramon (TWNA02 5) + Kokatorimon (MIST03 0); 3 Ogremon (OGRE11 0) +
  Ninjamon (MAYO08A 1) + Tyrannomon (KODA00 0); 4 Devimon (MGEN06 5) + Meramon (TUNN08 0, raised to 4000 HP) +
  Birdramon (GCAN10 0); 5 SkullGreymon (SAIB03 0); 6 Etemon (MAYO04A 0); 7 Giromon (FACT08A 0) + MetalMamemon
  (FACT02 4); 8 Mamemon (MIHA01 0) + MetalGreymon (MGEN98 0); 9 WaruSeadramon (OGRE11 3) + Tekkamon (MGEN12 0) +
  Digitamamon (MGEN99 3, lowered to 6000 HP); 10 Machinedramon (OGRE02 3: 9999 / 999 / 800, the retail final boss's
  numbers) + Piximon (TROP01 0) + Megadramon (MGEN10 6).
- **Story-only models crash battles [verified]:** loadBattleData starts animation 0x21 on every visible NPC; the
  first picks NPC_ANGEMON (EANG, 30 animation slots) and NPC_MYOTISMON (EVAN, 33) have no battle animations (floor 9
  crashed in startAnimation, anim.c:235); also NPC_ANDROMON, VADEMON, MONZAEMON, WHAMON, SHELLMON, BAKEMON,
  SEADRAMON. tower_floors.py refuses a foe whose model lacks slots 0x21-0x24.
- **Runs [verified]:** every floor 1-10 started its battle (versions loaded, no crash); the menu path (talk, floors
  cleared 3, Floor 4, Fight!) loaded Devimon (6800 HP), Meramon (4000), Birdramon (3700) and fought (lost without
  commands: Jijimon's house); section 0xFE unset 775-778 right after the warp (script log: op 0x1D 0x307-0x30A).
  The extra map files: 4 x (10 KB + 329 KB) in DW12MAP.BIN.

### 30.21 The crater's third look in step with the Infermon vision: 7 wins, not 8 (2026-10-20)

- **The user:** "the evolution into infermon isnt synched with the change of crater size". **Cause [verified]:** the
  visions change at 4 / 7 / 10 wins (FCS01.dws @tier: pstat 0xD9 wins -> tier 1 = 0-3, 2 = 4-6, 3 = 7-9, 4 = 10),
  but the open crater (FCSOUTH3) was picked by trigger 797 (8 wins, the user's first draft numbers, §30.6): at 7
  wins the Keramon -> Infermon vision played over look 2's buckled ground.
- **Change:** file_city_south.json's FCSOUTH3 variant trigger 797 -> 796; FCS01.dws's rim text for look 3 (`@rim`)
  tests 796; the test menu's tower line (devmenu.c tower_look) says look 3 from 7 wins; fc_south_look3.json's note
  and stages.py's header say 7. Looks now: 1 (cracks) 0-3 wins, 2 (buckled) 4-6, 3 (open crater, green floor)
  7-9, 4 (purple rift) 10 - each look arrives with its vision.
- **Runs [verified]:** g11_test rebuilt (disc: 0 problems, "screen 239 variant FCSOUTH3: trigger 796"; exe imports
  KERNEL32 / msvcrt / SDL3 / USER32). Hidden runs with 6 and 7 wins: at 6 the field shows look 2 and the touch
  vision is Keramon (0xFE = 0xCA); at 7 the open crater with the circuit floor and Infermon (0xCB).
  work/out/fcs_looks/sync_6_7.png.

### 30.22 Drafts: the tower room and WaruMonzaemon touched by the rift (2026-10-20)

- **The user:** "How could we change the arena with the tower, and warumanzemon to look like it has to do with the
  rift?", then "make some rough drafts i can choose from". Nothing in the game changed yet.
- **Arena (work/tools/arena_drafts.py -> work/out/rift_drafts/arena_sheet.png), each early (green) and 10 wins
  (purple):** A dark steel, rift-coloured lamps and cones, a dark crowd with pairs of glowing eyes, a light strip
  under the ring's lip; B the plate seams glowing over Mt. Infinity's circuit maze showing through the floor; C a
  crack across the ring that becomes a pit in its middle (circuit floor 800 down, walls lit from below); D the ring
  floating over the visions' floor of glowing squares (no fence, crowd, lamps or ground). Materials by CLUT and
  place [verified in an id render]: 0x3e20 plates (y = 0) and the side band (y > 0), 0x3e60 the centre disc,
  0x3ea0 fence, 0x3ee0 lamps (semi 0x28/0x29 their glass, 0x69 lit semi the cones), 0x3f60 stands, 0x3fa0 crowd
  (8-bit), 0x3f20 ground. All are background pictures (the room is our own render), so any of them is a picture
  change; per-stage looks need more arena versions (the variant table), and C's pit would block the ring's middle.
- **WaruMonzaemon (work/tools/waru_drafts.py -> waru_sheet.png):** type 70 (WARU, 12 bones), one 4-bit 256 x 128
  TIM, five CLUT rows [verified]: 0 head (eyes 7-9), 1 fur and belly greys (14-15 dark: stitches as thin lines,
  also the waist and soles as patches), 2 tail (reds 1-5), 3 bow (reds 1-5) and the belly light (yellows 11-14),
  4 claws. Parts: 0 body, 1 head, 2-3 tail, 4-6 the clawed arm, 7 the other arm, 8-9 legs. W1 shadow bear and W3
  (his own colours, rift eyes / heart / bow) are pure palette swaps; W2 (glowing stitches) needs the thin-line
  texels on a palette entry of their own; W4 (faces gone to wireframe) needs drawing code in the port. As his own
  copy (a new type) so WaruMonzaemon elsewhere stays as he is.

### 30.23 Built: the tower room in draft A, WaruMonzaemon as the shadow bear (W1), purple from 10 wins (2026-10-20)

- **The user:** "I like to top ones" (the top row of each sheet: arena A, WaruMonzaemon W1).
- **Room:** tower_arena.py now draws draft A (arena_drafts.py) into two folders: work/out/tower_arena/BTOWER (green)
  and BTOWERP (purple). tower_floors.json has `"late": {"trigger": 799, "file": "BTOWERP"}` and per group
  `late_trigger` 784-787 / `late_file` BTOWERAP-DP; tower_floors.py writes nine variants for screen 241 (each group
  green 775-778 and purple 784-787, then 799 the host-only purple room; the floor rows come first, so 799 only picks
  when no floor version is due) and TOWER.dws's `@go` (`IF trigger(799) then @go_late`: the purple group triggers),
  `@clear_versions` unsets all eight. Triggers 784-787 were free [verified: no other use in work/maps, tools, native].
  Cost: 9 more map files x 339 KB in DW12MAP.BIN.
- **Host:** work/tools/g11_rift_patch_sources.py (run by g3_build.py after G9): model.c uploadModelTexture recolours
  the CLUT in the read buffer before LoadImage when `component->digiType == 70` and `DW12_MAP_VARIANT_SCREEN == 241`
  (G9's pick, set at the start of loadMap: the map's NPCs load in loadMapEntities before CURRENT_SCREEN changes
  [verified, map.c 4194 / 4215]). Rules (row, first, last, dark / deep / glow) transform his own colours (no game
  colours in the code), green or purple by trigger 799 at upload. In the port the glow is a flat bright colour (no
  bloom).
- **Runs [verified]:** g11_test rebuilt (disc 0 problems, nine 241 variants; exe imports KERNEL32 / msvcrt / SDL3 /
  USER32). Hidden runs: 0 wins the green room and a dark host with green bow / tail / belly light; 10 wins the purple
  room and host; 10 wins with floor 10 due (787, pstats 0xD7 / 0xD8) the purple room with Machinedramon, Piximon and
  Megadramon. Not checked in a run: a full menu path to a purple floor fight (the trigger switch is generated like
  the green one, which was run in §30.20).

### 30.24 Devimon instead of Angemon in Jijimon's bigger house, once tower floor 9 is beaten (2026-10-20)

- **The user:** "substitute angemon with devimon in jijimons house. Just a fun little thing I believe will add to the
  atmosphere", then "Devimon should only be there when level 9 has been defeate in the battletower": floor 9's win
  is trigger 798 (790 + N - 1). Before that Angemon stands there as in the game.
- **Where [verified]:** the plaza's door to Jijimon's house (script 162 section 0x34) warps to screen 205 (ROOM10,
  the bigger house) when trigger 220 (Angemon joined), 214 or pstat 0x01 >= 50, else to 218 (ROOM08). Screen 205's
  head (MAPHEAD.SCN 0xCD, script 165): Jijimon (0x75) slot 0, Angemon (0x8E = 142, EANG, the story-only Angemon
  model) slot 1 when trigger 220, Tokomon (0x1E) slot 2. Angemon is the recordkeeper (talk 6: script 165 section 6
  -> JUMP_TO_FILE script 211 section 8, the hints).
- **Change:** work/maps/jijimon_house2.dws (an `overrides` entry for screen 205): its head places Angemon (record 1)
  when 220 and not 798, Devimon (0x82 = type 130, EDEV, the city Devimon of screen 217; record 3) when 220 and 798;
  `#lift-script 165 r` keeps the house's events. g9_maps.py's overrides take `"npc_copies": [{"from": 1, "set":
  {"type": 130}}]` (and `"npc_types"`): the retail .MAP is decoded, a copy of Angemon's record (place, talk 6) with
  Devimon's type appended, re-encoded and repointed (ROOM10.MAP into DW12MAP.BIN). Both records have talk 6: the
  talk and the dialogue owner find the placed one (scriptIdToEntityId, script_value.c:131, checks ENTITY_TABLE
  [verified]). Script ids after the overrides moved up by one (TRICUST1-3: 229-231); nothing refers to them by number
  [verified: all by $ID_].
- **Runs [verified]:** g11_test rebuilt (disc 0 problems, "NPC record 3: a copy of 1 with type 130"; exe imports
  KERNEL32 / msvcrt / SDL3 / USER32). Hidden runs with trigger 220: floors 1-8 beaten (790-797) -> Angemon stands
  there, "Angemon: Welcome back, Ax."; floor 9 too (798) -> Devimon in his place, "Devimon: Welcome back, Ax."
  (work/out/rift_drafts/jijimon_angemon_devimon.png).
- Pictures for the user the same day: work/out/fcs_looks/crater_4_looks.png (the four FCSOUTH backgrounds as built),
  visions_all.png (the four visions through the --vision hook, five moments each), work/out/rift_drafts/
  tower_green_purple.png.
- Still open (noted earlier, [I]): the mod's "Jijimon moved after the final boss" (trigger 50) covers 218 only; 205 now has
  its own override script, so the same two edits could go in.

### 30.25 File City's corruption, step 1: residents, night by day, Overdell's music (2026-10-20) [agent; checked by me]

- **The user's decisions:** as the visions are seen, the city changes: egg -> Tsumemon seen: every baby (Fresh)
  resident becomes Tsumemon; Tsumemon -> Keramon seen: every In-Training resident becomes Keramon; the sun: "When
  night: night. When dusk: dusk. When day: night"; Overdell's music. Later (not built yet): the Infermon step
  changes "things in the city" (my proposal: night + music + Coelamon shadows + Cherrymon + Jijimon's worry), 10
  wins: the Diaboromon watcher, Soulmon that only say "...", glitched lines; after Diaboromon (789) all goes back and
  the city celebrates. Dropped by the user: cracks on the plaza, a scared partner, screen glitches, Keramon in the
  market (beyond the remapped Tsunomon).
- **work/tools/g11_city_patch_sources.py** (g3_build.py after g11_rift, when TSUM and KERA exist): gates are
  parameters: --fresh-triggers 780-783 (any vision seen), --training-triggers 781-783, --dark-triggers 782,783
  (night + music; my proposal, the user may move it), --end-trigger 789, --city-bgm 0x1C, --dark-bgm 0x05 (Overdell,
  screens 34/35 DGHA01/02). `dw12CityAffected()`: DW12_MAP_VARIANT_SCREEN (G9, set at loadMap's start; the map
  head's ops run after loadMap) in the File City list and !789.
  - Residents: `dw12CityType` maps Fresh 1/15/29/43 -> 201 (Tsumemon) and In-Training 2/16/30/44 -> 202 (Keramon) in
    overworld.c loadMapDigimon (MAP_DIGIMON_TABLE typeId), script_interp.c LOAD_DIGIMON / SET_DIGIMON and
    UNLOAD_DIGIMON (script 166 unloads Botamon by type). Their animation tables cover the retail ones; their talk
    scripts are unchanged (the name box shows the new species).
  - Night by day: map.c updateTimeOfDay loads MAP_CLUTS[2] and night lights in day hours on outdoor city screens,
    renderMap's 6:00 change goes to night, tickDaytimeTransition blends night -> dusk at 16:00;
    DW12_CITY_NIGHT_BY_DAY remembers whether the loaded screen is drawn so (a trigger set on the screen applies at the
    next load). HOUR and schedules untouched.
  - Music: playBGM maps 0x1C -> 0x05 (every SET_BGM, replays after battles, the jukebox).
  - File City list (56): plaza 168-179, 204; market 180-203; 205, 206, 207, 208, 209, 211, 213-218, 223, 235;
    236-238; mod 239 (File City South) and 240 (Triceramon's shop, its door leads to 239). Not 210/212/219 (Mt.
    Infinity), 241-243.
- **Runs [verified by the agent; sheet checked by me]:** work/out/city_corruption/city_corruption_sheet.png and
  residents_closeup.png: no trigger retail; 780 babies -> Tsumemon (168, 204, 206, 211, 216, 218); 781 Tanemon /
  Tsunomon (market) / Tokomon -> Keramon; 782 at 12:00 plaza, market, 239 drawn as night (brightness as at 22:00)
  with Overdell's music (WAV correlation 0.92 / 0.82 / 0.92); 17:00 dusk; 05:58 stays night past 6:00; 15:58 blends
  to dusk; 782 + 789 retail. Disc 0 problems; exe imports KERNEL32 / msvcrt / SDL3 / USER32 [checked by me]; no
  new warnings. Not run: 238, 207, 236/237, 240; 783 alone (same path).
- **PS1 note [I]:** with Keramon (130 KB MMD) the PS1 NPC heap overflows on the plaza, market and Jijimon's house;
  the native port's 4 MB overflow room takes it ("budget beyond PS1").

### 30.26 Research for the next steps: Coelamon's shadows and the night visitors (2026-10-20) [agents, read-only]

- **Coelamon's shadows** (work/out/city_corruption/coelamon/, mock-ups mockup_shadows_day / night_strong .gif):
  screen 5 (MAYO05) instances 0x0d-0x1c are a self-looping shadow: 16 one-frame instances (sprites 48-63, 4-bit,
  CLUT row 1, every entry semi-transparent, transparency 2 = subtractive) staggered 4 ticks apart in a 64-tick cycle
  = one fish circling (3.2 s a lap); script 6's head shows them (SET_OBJ_VISIBILITY 00 N 00 shows, 01 hides);
  0x1d/0x1e swim away (MOVE_OBJECT_TO), 0x1f-0x21 splash, 0x22-0x24 ripple ring, 0x25-0x27 dive.
  renderMapOverlays (overworld.c:436) advances every instance's frames whether shown or not, so loops need no
  script. Plaza (168-179): free 4-bit CLUT rows 13-15, room for the 16 frames in unused texels, instances fit
  (<= 176 of 188), sprites don't on 179 (180 max): 8 headings there or a raised LOCAL_MAP_OBJECTS. Sort point
  (0, 0, 6000) puts them behind Whamon / foam / pier. g9 apply_art would need to take objects too. Smoother option:
  native code moving one instance per shadow along a path (like the Ninjamon effect, overworld.c ~776).
- **Visitors** (work/out/city_corruption/research/): plaza 168-179 heads (MAPHEAD 0xA8-0xB3, one shared block,
  script 162) place at most 3 NPCs (pstat 0x2A); recs: 0 Yuramon day, 1 Sukamon night (239), 2 Andromon day random
  (240), 3 Kokatorimon (250/84), 4 Greymon / 5 Airdramon only by events, 6 Tanemon/Palmon/Vegiemon, 7 Whamon (224).
  Market 180-203: identical records, one shared head (cap 3, pstat 0x26), script 163. Limits: 8 records
  (MAP_DIGIMON_TABLE[8]), 5 species (NPC_MODELS[5]); raising 8 rejected (about 190 loops, entityCheckCollision's
  10/11 codes). Recommended: a load-time record overlay table (screen range, trigger 783, !789, hour window, slot,
  full record) + overrides for the plaza/market heads (one .dws each via `#lift 0 $SCREEN`) with "..." talk sections
  13+; the watcher (Diaboromon 0xCC) placed with autotalk (SET_DIGIMON 0xCC 1 1) and UNLOADed in his own section
  (guard pstat 0xDB); Cherrymon (type 121, JURE: slots 0, 29, 30 only, no walking, no battle) in File City South
  (screen 239, one record, spot F1 (-1788, 2350)). Spots drawn: watcher W1-W3, Soulmon lanes S1-S3, market paths,
  Cherrymon F1-F3, P1, M1.

### 30.27 Research: mist, Cherrymon behind the meat farm, Diaboromon on Jijimon's roof (2026-10-20) [agents, read-only]

- **The user's decisions (2026-10-20):** night look and Overdell's music from the Tsumemon -> Keramon vision (781);
  Cherrymon from the Keramon -> Infermon vision (782/783), behind the meat farm, always facing the Tamer; Coelamon
  shadows gliding smoothly; one Soulmon in the market (no others); no cracks / scared partner / screen glitches /
  market Keramon. The watcher becomes a once-only roof cutscene (below). A faint mist to be looked into.
- **Mist** (work/out/city_corruption/mist/): Misty Trees' mist is code, overworld.c:518 renderMist, called from
  renderMapOverlays on screens 115-119, 121 (and 163/220 until trigger 0x155): 8 full-screen POLY_FT4 at org[20]
  (over characters, under the HUD); layer A quarter-add colour 0x96 CLUT 0, layer B add colour 0x50 CLUT 1 (5 on
  MIST05), mirrored, drifting opposite ways; texture an extra 4-bit 256x200 image at VRAM (704,0) with CLUTs on row
  486; tickRemoveMist (overworld.c:980, routine 0x25) fades layer B only. In the city (704,0) is taken; VRAM
  (576-703, 256-511) was free in every dump [V for those dumps, I during battles]. Plan A: a copy of renderMist
  with MIST01's texture uploaded there at map load, gated like the night look, lower colours (quarter: 0x26/0x14,
  about +27). Drafts: haze 1/4 and 1/2, ground puffs, combined, tints (neutral, blue-grey, violet).
- **Cherrymon** (work/out/city_corruption/cherrymon/): farm sizes by version: small (Tanemon) 168/171/174/177/204,
  medium (Palmon, trigger 246) 169/172/175/178, large (Vegiemon, 225) 170/173/176/179 with a fence drawn in the
  picture at z 2800-2930. Spot (-1550, 0, 2300), cell (34, 26): behind the beds on small/medium, inside the fence
  at the back of the middle beds on large (behind the fence his 1180-unit crown leaves the picture; alternative B
  (-1200, 2350) behind the shed, large only). Record: type 121, follow_mode 2, tracking_range 10000 (square around
  home; mode 2 only rotates and plays slot 0, overworld.c:1216/1368), turn 0x71/tick (~0.9 s a half-turn), talk 13
  (needs a section). Slot 2 (Andromon: only his random day visit is lost); not 4/5 (Greymon / Airdramon events may
  be pending at 782: their scripts load those slots by type). Head: after Whamon at 0x2496, before the event
  checks, LOAD/SET 0x79 slot 2 without counting toward the cap (pstat 0x2A); skip the Andromon block then. Budget:
  stage 4 = 5 species (farmer, Whamon, Cherrymon, one resident, Diaboromon): the maximum. Animation table only 31
  entries: never play slot 31+ on him.
- **Roof cutscene** (work/out/city_corruption/watcher/): entries: market script 163 section 0x34 -> plaza arrival 0;
  Green Gym (112) script 108 section 0x33 -> arrival 1; no script op reads the previous screen: proposed C hook
  `writePStat(0xDC, PREVIOUS_SCREEN)` before runMapHeadScript in changeMap. Entry order: head, setupMap, section
  0xFE, the WARP_TO's section, checkMapInteraction. Camera: MOVE_CAMERA_TO_ENTITY (0x50 00 id speed) +
  WAIT_FOR_ENTITY 0xC8; a scene must move the camera back to the Tamer (0xFD) itself (MOVE_CAMERA_TO's tick
  function is void but used as int in the port: avoid). Roof: crate house (168-173) about 750 up, dog house
  (174-179) about 1000-1100 [I]; the house's overlay pieces sort at depth 14286 / 13839, so he sits on the front
  half: (84, -750, -436) and (120, -1104, -570). SET_DIGIMON places x, y, z as given; nothing snaps NPCs to the
  ground. Idle (bn01) is already a gargoyle crouch. Bones: hip, belly, chest (spike), head (no neck), shoulder
  plates on own bones, upper arm, forearm, hand, two claw groups, thigh, shin, foot. A held squat (the user's leg
  picture + the film's arms) drafted from victory slot 0x0B, storable in DIAB's empty slot 0x06 (+2 KB).
  Plan: one override .dws for 168-179 hooking the end of 0xFE: once (trigger 788) when 783 and !789 and he came
  from 112 or 180-203: LOAD/SET 0xCC slot 1 (Sukamon's night record via the overlay table, talk 0x0D), camera to
  him, hold, camera back, UNLOAD_ENTITY 0x0D (guard: pstat 0xDB set by the overlay). PLAY_ANIMATION in the port
  writes a bad value into talk id 0x0C's NPC (Whamon): use 0x0D.

### 30.28 File City's corruption, step 2: night from 781, Coelamon's shadows, the NPC overlay table, a market Soulmon (2026-10-20) [agent; checked by me]

- **Night look + Overdell's music** now from 781 (g11_city_patch_sources.py DARK_TRIGGERS default [781, 782, 783]).
- **Coelamon's shadows** (work/tools/g11_shadows_patch_sources.py, after g11_city in g3_build.py): drawn by game
  code, not map data: MAYO05's sprites 48-63 packed into a 128x96 atlas at texel (112, 0) of the plaza's 4-bit page
  (VRAM 668,0; checked free on all 12 versions, CLUT rows 13 night ramp / 14 the river's own), uploaded at the end of
  loadMapObjects, drawn at the end of renderMapOverlays as 4-bit subtractive POLY_FT4 on 168-179 when 782/783 and
  !789; three uneven loops (the research's A/B/C, laps 291/269/257 ticks), frame by heading, scale 20/16, 18/16,
  17/16, sort depth from world (0, 0, 6000). native_build.py marks them Native_MapPrim(prim, 2).
  work/native/sdk/gpu_hd.c GpuHd_Triangle: subtractive overlays skip the HD "overlay is a cut-out" test (it drew
  them as solid black on 179's night water) [diff checked by me].
- **NPC overlay table:** registry "npc_overlays" rows {screens [a, b], triggers (any of 4), until, hours [from, to)
  wrapping, slot, npc (copy_npcs spec)} -> g9_patch_sources.py DW12_NPC_OVERLAYS / dw12ApplyNpcOverlays(mapId) at
  the end of overworld.c loadMapDigimon. Overrides take "screens": [...] (one script per screen).
- **Market Soulmon:** row: 180-203 slot 7 (Ogremon, a random visitor on 234) -> screen 35's Soulmon (type 107,
  Ogremon's path, walks, waits 120, talk 13), 783, until 789, hours 20-16; work/maps/market.dws (24 overrides via
  `#lift 0 $SCREEN` + `#lift-script 163`): places him before the day/night split, skips Ogremon's block then, section
  0x0D "...". Script ids: TRICUST* now 253-256.
- **Runs [agent; sheet checked by me]:** work/out/city_corruption/step2/step2_sheet.png, shadows_168.gif /
  shadows_179.gif: 781 night without shadows; 782 shadows on 168, 179, 173; dusk (176) in the river's colours; 789
  none; market Soulmon at 12:00 and 22:00, "Soulmon: ...", none at 17:00 or with 789. Disc 0 problems; exe imports
  KERNEL32 / msvcrt / SDL3 / USER32 [checked by me]. Not run: sorting against Whamon / foam / pier in one shot; the
  river's own shadows on screen 5 after the HD fix; a PS1 emulator. The exe grew to 720,896 B (INVENTORY 0x80148380).

### 30.29 Step 3: Soulmon from 6 wins, Cherrymon behind the farm, Diaboromon's roof scene with his squat (2026-10-20) [agents; checked by me]

- **The user's decisions:** Soulmon (market) from 6 tower wins (trigger 795), lines "I used to be a police
  officer..." / "I protected the city..."; Cherrymon spot A in every plaza version, slow creepy turn, "..."; the roof
  scene once, from the market or the Green Gym, after the Diaboromon vision, ~3 s; Diaboromon in the drafted squat;
  mist: haze 1/4 + ground mist, neutral grey (being built, §30.30).
- **Squat pose:** work/tools/dw1_new_species.py `--held-pose SLOT=FILE` (eased slerp from the idle's first frame
  into the pose, then held; refuses a non-empty slot or a skeleton mismatch), build_species_batch.py passes
  species.json "held_poses"; DIAB: {"0x06": "work/species/diab_squat_pose.json"} (our bone values only). DIAB.MMD
  152,584 B (was 150,402); every other animation byte-identical; backup work/out/species_backup/
  DIAB_20261020_before_held_pose/. Rebuild: `python -P -E work/tools/build_species_batch.py work/species/species.json
  work/extracted work/dw1/disks/us work/dw1 work/out/species --only DIAB` (with a clean work/dw1).
- **Overlay rows** gained "until" lists (up to 2), "from" (previous-screen ranges, checked against PREVIOUS_SCREEN,
  set by changeMap before the head) and "flag" (a pstat set to 1 when the row applied, else 0; 0xDB for the roof).
- **work/maps/plaza.dws** (12 overrides 168-179, script ids 253-264; TRICUST 265-268): `#lift 0 $SCREEN` head with
  Cherrymon (LOAD/SET 0x79 slot 2) after Whamon's block, not counted toward pstat 0x2A, not on a visit where the
  Greymon (87 & !205) or Airdramon (354 & !88 / !355) event is due [my edit: both events battle on the plaza and
  Cherrymon's 31-entry animation table can't take loadBattleData's slot 0x21]; Andromon's block skipped while he's
  there; Sukamon's skipped when 0xDB = 1. `#lift-script 162` + the roof scene at the end of 0xFE: SET_TRIGGER 788,
  LOAD/SET 0xCC slot 1, DELAY 20, MOVE_CAMERA_TO_ENTITY 0x0D (40), wait, PLAY_ANIMATION 0x0D 0x06, DELAY 60,
  MOVE_CAMERA_TO_ENTITY 0xFD (40), wait, UNLOAD_ENTITY 0x0D, UNLOAD_DIGIMON 0xCC. Section 0x0D "...". Rows: Cherrymon
  (168-179, [782, 783], until 789, slot 2, (-1550, 2300), follow 2, range 10000, talk 13); Diaboromon (168-173 at
  (84, -750, -436), 174-179 at (120, -1104, -570), [783], until [789, 788], from [112, 180-203], flag 0xDB, slot 1).
- **Slow turn:** g11_city_patch_sources.py `--slow-turn 121:0x20` in NPCEntityTickLookingAtTamer, File City only.
- **Market:** market.dws trigger 795; section 0x0D two boxes.
- **Runs [agent; sheet and strips checked by me]:** work/out/city_corruption/step3/ (step3_sheet.png,
  roof_from_market.gif / strips): Soulmon at 795 not 794; Cherrymon on 168 / 169 / 170 / 179, "...", turn steps
  <= 0x20; the scene from the market and from the gym, squat shown, gone afterwards, not replayed, not from Jijimon's
  house; 789 clears. Not run: a battle on the plaza with Cherrymon (now prevented by the guard; test pending in
  §30.30), Cherrymon's speed elsewhere, PS1 emulator. Note: Soulmon at 795 doesn't need 781, so a player who skipped
  the Keramon vision meets him in daylight colours.

### 30.30 The mist (haze 1/4 + ground mist, neutral grey); Soulmon needs the night look (2026-10-20) [agent; checked by me]

- **work/tools/g11_mist_patch_sources.py** (g3_build.py after the shadows): reads MIST01's texture / CLUT rows and
  the plaza's lake cells from work/dw1/disks/us at build time (no game data in git). Haze: a copy of renderMist at a
  quarter of its colours (0x26 / 0x14), same drift, org[20] (characters in it, HUD / menus / text sharp). Ground:
  additive 64x32 puffs cut from the same texture on a drifting lattice over walkable cells + the plaza's lake, each
  sorted at its ground point's depth like map overlays (legs in the mist), colour 26, at most 200 a frame
  (`--max-puffs`). Screens 168-204 and 239, not indoor (flag 0x40); on when dw12CityDark() holds at the screen's
  load (781-783, !789).
- **VRAM:** page (640, 256): texture y 256-455, puff 456-487, CLUT rows at (656-703, 488); uploaded every load.
  (576, 256) was taken by battle technique-effect models (battle_effect.c slots 0-7) [V]; page 640 is slots 8-15's:
  the mist skips drawing while any of them is taken and re-uploads after them and after every battle.
- **Soulmon:** overlay rows gained "also" (a second any-of group that must match too); his row [795] also
  [781, 782, 783]; market.dws skips placing him (Ogremon's block still works) without the night look.
- **Runs [agent; sheets checked by me]:** work/out/city_corruption/mist_built/: mist_781_sheet.png (plaza lake / Item
  Bank, market, File City South at 12:00 and 17:00, 783 at 22:00), mist_off_sheet.png (780, 781+789, room 205, none),
  plaza_lake_782_mist_shadows.gif; VRAM intact with menus and during/after a battle; no packet overflow.
  greymon_event_sheet.png: 782 + 87 (not 205): the Greymon event battle ran in the mist without a crash, Cherrymon
  absent that visit, back on the next. Soulmon table: 795 none; 795+781 yes (12:00, 22:00), 17:00 none, +789 none;
  Ogremon still with 234 when Soulmon is absent. Disc 0 problems; imports KERNEL32 / msvcrt / SDL3 / USER32 [checked
  by me]. Exe 755,712 B (PS1 heap about 34 KB smaller).
- **Cost:** with the mist the PC renderer's share of a frame goes from about 15 % to 40 % (CPU ~50 % -> ~115 % of a
  core); still 20 fps, 0 late frames. Knobs: --max-puffs, the puff spacing.
- Not run: battles with > 8 effect models (the hide/re-upload guard), screen 204, other plaza / market versions than
  168 / 180, the Airdramon event, evolutions in the mist, the screen-change sweep into a misty screen, a won battle on
  the plaza, PS1 emulator. Control exe work/native/build/g11_nomist (git-ignored) can be deleted.

### 30.31 Step 4: the city follows tower wins; "Recruit all Digimon"; the tower crowd's eyes move (2026-10-20) [agent; checked by me]

- **The user:** "dont tie city changes into seeing the evolution scene, tie it to levels in the tower"; the tower
  will be locked behind the end-game boss, so the Greymon / Airdramon plaza events won't be pending (the guard in
  plaza.dws stays, harmless). Gates now (floor N beaten = 790 + N - 1): 1 win (790) babies -> Tsumemon; 4 wins (793)
  In-Training -> Keramon, night look, Overdell's music, mist; 6 wins (795) market Soulmon (also 793); 7 wins (796)
  Coelamon's shadows, Cherrymon; 10 wins (799) the roof scene; all off at 789. The crater's visions and looks
  (FCS01.dws) unchanged. Changed: g11_city (fresh [790], training [793], dark [793]), g11_shadows (--triggers 796),
  file_city_south.json rows, plaza.dws, market.dws, devmenu.c (`city_look` in the tower line).
- **F1 -> World -> "Recruit all Digimon"** (devmenu_game.c Dev_RecruitAll): sets each recruit's join triggers (the
  ones its retail script sets at "<X> joins the city!", e.g. Greymon 205 + 87, SkullGreymon 226 + 129 + 266,
  Mojyamon 252 + 107, Nanimon 253 + 48 + 333 and pstat 0x15 = 1; 50 Digimon), skips those already recruited, then the
  game's recalculatePPandArena(): prosperity (pstat 0x01) 100 = Rookies 1, Champions 2, Ultimates 3 (Numemon /
  Sukamon / Nanimon 1). Not set: trigger 50 (game beaten; Devimon / Airdramon / MetalGreymon join at the ending,
  script 184), item rewards, Jijimon's news triggers (he tells them one per talk, then gives the prosperity medal).
  Verified: plaza 179 (top) after the button, market 192, recruits in their rooms (207, 211, 213, 216).
- **Tower eyes** (work/tools/g11_eyes_patch_sources.py, last in the G9 block): arena_drafts.draft(..., eyes) lists the
  eye pairs instead of baking them; tower_arena.py writes BTOWER / BTOWERP without eyes + eyes.json (62 green, 195
  purple pairs: more than the 188 instances, so game code). Each pair a 20x16 4-bit additive sprite with draft A's
  glow, VRAM (640, 0), CLUT row per room at (0/16, 486) [V unused in room and battle dumps], uploaded on screen 241's
  load (green / purple by the variant file), drawn at org 0xffe (just in front of the background). Looks: still;
  a glance (1 picture pixel to its side for 0.8-2 s); a blink (3 ticks at a quarter); each pair its own 7-12.5 s
  cycle. Fights on floor 1 (BTOWERA) and 10 (BTOWERDP) ran.
- Runs: work/out/city_corruption/step4/ (step4_wins_sheet.png, step4_recruit_sheet.png, step4_tower_sheet.png,
  tower_eyes_green.gif / purple.gif). Disc 0 problems; imports KERNEL32 / msvcrt / SDL3 / USER32 [checked by me]. Exe
  759,808 B (INVENTORY 0x8015188C).
- **Open:** the sprout in the plaza's lake planter (the user wants it gone for a spooky Digimon) is not an NPC: it is
  plaza instances 68-70/72 (sprites 84-91, 96, a 4-frame bob at (476, 168), CLUT 4) [V, screen 168]; hiding it =
  SET_OBJ_VISIBILITY 00 N 01 from the head (or setMapObjectsFlag in C). Asked the user: Cherrymon there, or another
  Digimon (which slot / the 5-species limit).

### 30.32 The broken HUD bars: a 5th NPC species overwrites the HUD's CLUT (2026-10-20) [agent; code checked by me]

- **Symptom (the user's screenshots, images 34 / 35):** the partner bars' fills olive, the face icons dark green, on
  every screen once it happened, until a reload.
- **Cause [V]:** NPC model slot k puts its texture CLUT at (32 + 16k, 488) (model.c:3387 loadMMD and 3660
  loadMMDAsync: clutPage = ((((k << 4) + 0x20) >> 4) & 0x3F) | 0x7A00); slot 4 = (96, 488) is SYSTEM_W.TIM's CLUT
  block (ETCDAT\ETCTIM.BIN, loaded only at game start / load, main.c ~3793-3837): renderStatusBars
  (partner_impl.c:2155-2182) draws with (96, 498 / 503) (and the frame with 500); the menus' type / tech icons use
  rows 488-490. Retail never loads a 5th species on the plaza (3-visitor cap); the roof scene did (Cherrymon outside
  the cap + Kokatorimon + farmer + Whamon + Diaboromon), and his 16-row CLUT overwrote 488-503 for the session.
  Matched exactly in VRAM dumps and in the screenshots' colours. Not the cause: night CLUTs, transitions, mist, eyes,
  WaruMonzaemon's recolour, shadows, the HD renderer (36 dumps unchanged there).
- **Fix (being built, §30.33):** slot 4's CLUT at (240, 488) (clutPage 0x7A0F; free for 16x24 in 54 dumps, no disc
  TIM or code uses it), in g7_patch_sources.py. A save that saw the bug is fine after a reload.
- Reproducer: scratchpad hudbug/run.sh roofmkt with cards/card1_no788.mcd (the user's card with 788 cleared).

### 30.33 Research: a 1.5x final-boss Diaboromon (2026-10-20) [agent, read-only]

- **The user:** make the final boss "larger like machinedramon"; picked 1.5x.
- **Size in DW1 [V]:** the mesh, plus DIGIMON_DATA radius / height (params.h DigimonPara); no per-type scale table,
  except Meteormon (0x71): a root-bone scale 0x1800 set in model.c:2840, battle_main.c:857 and 2862. Machinedramon
  is just a big mesh (top 650, data r 400 / h 600); Diaboromon now 573 tall (mostly the head spike), r 296.
  dw1_new_species.py (~1531) writes height = idle mesh top, radius = 0.6 x widest point.
- **Battle [V]:** the battle keeps the field view from the talk (feet of the Tamer at its centre, map.c:4591); a
  bigger radius makes the Tamer talk from further back, so a 1.5x boss's head leaves the view unless a script moves
  the camera to him (MOVE_CAMERA_TO_ENTITY). Radius drives melee distance (battle_main.c:1349 / 1265), contact range
  (:1630), hit sparks and projectile hit tests (battle_effect.c:2103-2169, 4913), shadow (drop_shadow.c:40), bubbles,
  aura sizes; the HP bar and damage numbers follow bones. A root scale would also brighten his lighting in the port
  (GsSetLightMatrix with the scaled matrix, libgs.c:566).
- **Recommended:** a hidden species copy built at size 1.575 (DIAX, type 206, after DEGG; species.json "cname"
  DIABOROMON_BOSS, g3_patch_sources.py cname() to honour it; standard_moveset.json slots copied from DIAB); the Data
  Arena's boss 204 -> 206 (dw2_room.py arena --boss, DATAARENA.dws LOAD/SET 0xCE); camera to him in section 5 before
  his text and back after UNLOAD (as the roof scene); optional ARENA_VIEW dist 4200 -> 5000 (a margin for his head,
  the Tamer nearly in view). Expected data r ~444 / h ~860 [I]. The partner Diaboromon, the crater vision and the
  roof scene keep type 204 at 1x. Pictures: work/out/final_boss/ (lineup.png, room_1x_vs_1.5x.png, battle_1.5x.png).

### 30.34 Step 5: mist + music at 7 wins, shadows only in the dark, Cherrymon in the centre, Myotismon, the fountain, purple at 9 (2026-10-20) [agent; checked by me]

- **The user's decisions:** mist and Overdell's music at 7 wins (night look and Keramon stay at 4); Coelamon's
  shadows only when dark (night-by-day and real night, not dusk), plus a 4th swimmer where they circled; Cherrymon in
  the plaza's centre (the baby's spot outside the Item Bank), the baby and Kokatorimon not placed then (the planter
  idea dropped; the sprout stays); Kunemon -> Myotismon at 8 wins, "I have a bad feeling|about this..."; the
  market fountain's water darker; the Diaboromon vision and the purple at 9 wins, "Enter?" at 10.
- **Gates now:** 1 win (790) Tsumemon; 4 (793) Keramon, night look, darker fountain; 6 (795) Soulmon (also 793); 7
  (796) mist, Overdell's music (g11_city `dw12CityGloom`), shadows A-D, Cherrymon; 8 (797) Myotismon; 9 (798) the
  Diaboromon vision (FCS01 tier 4 = 9-10), FCSOUTH4, the purple tower room ("late" 798) and WaruMonzaemon
  (--late-trigger 798); 10 (799) Enter? and the roof scene; all off at 789.
- **Cherrymon:** (-162, 0, -2352) = plaza record 0's spot, record slot 2, pstat 0xDD notes him; the head skips record
  0, record 3 (both blocks) and Andromon. Fully in the picture on all 12 versions; walkable around him.
- **Myotismon:** type 66 (has battle animations), market record 3 (Kunemon), outside the 3-visitor cap, talk 0x0E.
- **Fountain:** a dimmed grey-teal copy of the market's CLUT row 6 at map load on 180-203 (--fountain-dim / -mix /
  -tint); the rings and jets change, the basin's still water is background art and stays blue.
- **Shadows:** swimmer D at picture (584, 188); none at 16:00-19:59.
- **HUD fix:** g7_patch_sources.py: NPC model slot 4's CLUT at (240, 488) (0x7A0F) [checked in the diff]. Tested by
  forcing a 5th species at the night market (new test hook `--npc N:RECORD`): (96, 488-503) unchanged, bars / icons
  right, the 5th species' own colours right. With today's gates no city screen reaches 5 species anyway.
- **Runs:** work/out/city_corruption/step5/ (step5_wins_sheet.png and others). Disc 0 problems; imports KERNEL32 /
  msvcrt / SDL3 / USER32 [checked by me]. Test hooks: `--npc`, `--log-pos` prints the music id.

### 30.35 Step 6: Cherrymon in the statue's place at 0.8x, market Tsunomon / Elecmon, the dark fountain, the 1.5x boss built, roof-scene resets (2026-10-20) [agent + me; checked by me]

- **The user's decisions:** Cherrymon replaces "the scarecrow" (= Kokatorimon's statue of the Tamer by the Item Bank)
  and is a bit smaller; market Elecmon -> Keramon at 4 wins; market Tsunomon -> Tsumemon at 1 win (then Keramon at
  4); the fountain clearly darker; the 1.5x boss with the arena's camera pulled back ("approve everything"); the roof
  scene again after the F1 floor setter or a rewatched Infermon -> Diaboromon vision.
- **The statue [V]:** plaza overlay instances 0x1B-0x20 (8-bit), shown by script 162 section 0xFE once Kokatorimon
  joined (250), cells 33-35 x 69-70 blocked; the same on all 12 plaza versions. plaza.dws: from 796 until 789 the end
  of 0xFE hides them and Cherrymon stands at (-1620, -1950) (70 left of the pedestal so the Item Bank door's path
  stays free); the baby is back; Kokatorimon stays away.
- **g11_city_patch_sources.py:** `--tsumemon-types 16` (Tsunomon: Tsumemon from 790, Keramon from 793),
  `--keramon-types 140` (Elecmon from 793; both live only in the market), `--npc-scale 121:0.8` (root-bone scale on
  File City screens only, like Meteormon's; collision / talk radius and height scaled; the scale divided out of his
  light matrix). Fountain: the jets / ripples CLUT row darker, plus a darkening layer of semi-transparent quads built
  from the retail pieces (basin, still water 50/50 with a murky grey-teal, the statue when it stands), behind the jets
  and characters, works with the HD pack; FOUNTAIN_STRENGTHS medium / strong, strong built.
- **Roof-scene resets:** FCS01.dws tier 4 asks "Look into the purple|light again?"; whenever the tier-4 vision plays,
  UNSET_TRIGGER 788. devmenu.c: the tower floors setter clears 788 when the count changes; the row shows "roof scene
  seen / not seen". (The user's card had 788 set from an earlier play; that was why the scene "didn't activate".)
- **1.5x boss built:** I built work/out/species/DIAX (`build_species_batch.py ... --only DIAX`; MMD 151,004 B, h 860,
  r 444, identical to the agent's trial) and re-exported the Data Arena with `--dist 5000` (backup of the 4200 export
  in the scratchpad's final_boss/DATAARENA_dist4200). Tests: 1.5x in the room, the camera to him and back, HP bar,
  hits on his body, his techniques, win ("data breaks apart", 789) and loss (life lost, Jijimon's) without a crash,
  partners Agumon / MetalGreymon / Diaboromon (mirror); the roof scene and crater vision keep the 1x type 204.
- **Build:** disc 23:02 problems 0 (INVENTORY 0x80152E10), exe 23:15, imports KERNEL32 / msvcrt / SDL3 / USER32
  [checked by me]. Test hooks added: --poke, --peek, --show-trigger. Pictures: work/out/city_corruption/step6/,
  work/out/final_boss/built/.
- **Open:** after the game is beaten (50), at night, in the HD views (hd 2 / HD pack) the Tamer statue on the market
  fountain isn't drawn (an old gpu_hd.c overlay_cutout fault at night); with the darkening layer it shows as a dark
  Tamer-shaped patch. Not fixed yet.

### 30.36 The roof scene at 9 wins (2026-10-20) [agent; checked by me]

- The user: "9 would be better. It would be more hype." The two Diaboromon overlay rows now trigger on 798 (with the
  Diaboromon vision and the purple); "Enter?" stays at 799. devmenu.c labels say so. Runs: 8 wins no scene; 9 wins the
  scene; 9 wins after a "Yes" rewatch of the purple vision (user's card copy) the scene again; 10 wins Enter?.
  work/out/city_corruption/step7/step7_roof_scene_9_wins.png. Exe imports KERNEL32 / msvcrt / SDL3 / USER32 [checked].
- **Story proposal (to the user, not built):** Machinedramon's broken data forms the egg under the meadow; the tower
  is WaruMonzaemon's feeding machine (every Digimon beaten in its ring feeds the egg: the visions / the crater follow
  the wins); he lures the Tamer with prizes; Jijimon's worry and legend lines, WaruMonzaemon's lines by stage, a
  reveal scene after floor 9, crater text "pulses in time with the fights"; ending options: WaruMonzaemon as the
  Server Room's last guard, absorbed by Diaboromon, or the city's Monzaemon corrupted.

### 30.37 Research: a Data Arena at least twice the size (2026-10-21) [agent, read-only]

- **The user (2026-10-21):** WaruMonzaemon waits in the Server Room as the last guard (a fight before Diaboromon);
  the Server Room bigger and more interactive (art: "try looking online for areas instead", an online-model search is
  running); the final arena at least twice the size.
- **Screen limits [V]:** picture at most 35 tile cells (MAP_TILES[35], map.c:3039; map.h:49), at most 11 wide x 8
  tall (handleTileUpdate's ladder, map.c:4786-4943, reaches MAP_TILE_X 7 / Y 5), at most ~31 drawn tiles (.TFS read
  into GENERAL_BUFFER 0x80010000 under the exe at 0x80090000: 512 KB; retail max 494,208 B); no empty (-1) tiles in a
  scrolling picture (updateTileRow, map.c:5350); only a 4 x 3 tile block in VRAM. Walkable floor: the 100 x 100
  collision grid of 100 units, +-5000. Camera: centres the Tamer at load, then follows by his screen motion and stops
  at the picture edges (tickCameraFollowPlayer, map.c:4591). Battles keep the talk view; fighters stay in a 280 x 200
  px box (entityCheckCombatArea, battle_main.c:1834), so a bigger arena changes the walk and the surroundings, not
  the battle framing. D77 has no texture animation in DW2 either.
- **Options:** A: floor 16 x 22 tiles (2.2x area), picture 6 x 5 (768 x 640, 30 tiles, .TFS 493,184 B), lens 7000 /
  1066 (keeps the 1.5x boss ~124-144 px), boss z 1430, walk 2611 units: fits as is. B: 24 x 28 (4.1x), picture 8 x 6
  (48 tiles, ~788 KB .TFS), lens 8000 / 1265: needs port changes (MAP_TILES / tiles[] >= 48, uploadMapTileImages'
  hard-coded width offset 0x1bb8 (map.c:4532), a bigger .TFS buffer, MAP_TILE_DATA pinned in ps1layout.ld).
  Atmosphere: streak walls above / below, an outer ring, a lit rim and a light curtain under it, a faint grid below;
  animated falling data as game code (like the tower eyes: D77's 9 streak sprites at VRAM (640, 0), ~500 streaks
  moved per tick, added-light quads at org 0xffe). Drafts: work/out/final_area/redesign/arena/ (compare_overviews.png,
  compare_views.png, anim_A_*.gif / anim_B_*.gif). Building A: dw2_room.py arena's generated floor / ring walls /
  6 x 5 picture / lens / boss z, re-export, disc + exe rebuild; optional arrival pan to the boss.

### 30.38 Research: the final area from online 3D models (2026-10-21) [agent; downloads checked by me]

- **Downloaded (CC0, OpenGameArt, no login; zips read with Python's zipfile, nothing run; git-ignored /work/vendor/
  [checked]; no executables inside [checked]):** work/vendor/web_quaternius_scifi_megakit_oga/ (Quaternius Modular
  Sci-Fi MegaKit, 191 glTF pieces) and work/vendor/web_quaternius_scifi_essentials_oga/ (Sci-Fi Essentials Kit, 37
  models), each with a LICENSE_NOTE.txt.
- **For the user to download (Sketchfab, login; CC-BY: credit needed):** Sci-Fi Room or Industrial Space (jimbogies),
  Sci-Fi Platform / Teleporter Pad (DevPoly3D), Sci Fi Spacestation Corridor (Siamak Tavakoli), Sci Fi Room
  (jimbogies); links and the full table in work/out/final_area/redesign/online/notes.md. Two have Sketchfab's NoAI
  tag (left alone). Excluded: NC / ND licences, other franchises' fan art, an AI-generated room.
- **Mock-ups (work/out/final_area/redesign/online/):** hall/hall_mockup.png (Server Hall, 896 x 512, ~4x today's
  room: sealed gate, two power consoles, two log terminals, recovery pod, server racks, two data echoes),
  chamber/chamber_mockup.png (WaruMonzaemon's chamber: dais, duel plate, throne gate to the egg), arena/
  arena_mockup.png (a round plate in the void), route_map.png (crater -> 242 Server Gate -> 244 Server Hall -> 245
  Chamber -> 246 Egg Chamber -> 243 Data Arena). Made with prerender.py (220 DW1 units / m), graded purple, fitted to
  one 256-colour palette; glows painted in afterwards.
- **prerender.py needs for whole rooms:** emissive (glowing) materials, a fresh per-room palette (today it reuses the
  screen's), floor -> collision cells.
- **Engine facts [V]:** SET_RECT_IMPASSABLE only blocks (opening a gate needs a reload / variant / a hook); no script
  op saves (the save menu opens only from the partner's sleep code, partner.c ~316-330); SET_STAT on current HP / MP
  heals (capped); overlay instances can cycle 8 frames with per-frame palettes; free screens 244-246, 250-252; free
  triggers 765-769; WaruMonzaemon's recolour tests screen 241 only (one line to widen).
- DW2 fallback survey: work/out/final_area/redesign/server/candidates_sheet.png (maps 27, 11, 24, 30 the best; all
  640 x 256).

### 30.39 The final area redone: the crater -> WaruMonzaemon's Rift Chamber (242) -> the bigger Data Arena (243) (2026-10-21) [in progress]

- **The user's decision:** "jump down the hole and arrive in the chamber mockup. Then you defeat the warumanzaemon
  and go through his door to get to diaboromon who is inside the new larger arena you made with the animations".
  The Server Hall and other rooms are dropped. Arena: option A (§30.37) with animated falling data (being built
  first). Diaboromon's record raised to the caps (9999 HP / MP, 999 Off / Def / Spd / Brn: he was 2500 / 250 -
  weaker than tower floor 10).
- **Rift Chamber (offline part done, build after the arena):** work/tools/final_chamber.py + work/maps/
  final_chamber.json build work/out/final_area/CHAMBER (sealed) and CHAMBERO (open, the variant for trigger 765)
  from the Quaternius MegaKit through the game's camera (6 x 4 tiles, projection 1150; glowing trims and lamps,
  point lights, bloom, the purple grade, a fresh 255-colour palette with ordered dithering), collision from the
  geometry (exit 110 the way-back pad -> 239:3; step-on 60 the entrance band; 61 the duel plate's centre (rematch);
  95 / 111 the gate's foot: sealed text / exit -> 243:0), 4 column fronts as overlay pieces at VRAM (384, 0), lights
  from ICSA02 (screen 98), arrivals 0 (landing, (0, -1450)) and 1 (in front of the gate, (0, 220): DATAARENA's exit
  0 -> 242:1). Draft script work/out/final_area/built_chamber/draft/CHAMBER.dws (765 WaruMonzaemon beaten, 766
  entrance seen; per-visit pstats 0xDE / 0xDF), planned_edits.txt (the 242 registry entry "Rift Chamber" with the
  variant, g11_rift's screen test 241 || 242, the FCS01 jump: white flash, pause, warp, a thud on arrival).
  WaruMonzaemon drafted at HP 9999, MP 8000, Off 950, Def 850, Spd 800, Brn 850, his retail techniques. His lines
  (mine, fit 3 lines x 232 px): see the draft script.

### 30.40 The bigger Data Arena built (option A), falling data animated, the boss at the caps (2026-10-21) [agent; checked by me]

- **dw2_room.py arena** new options (none = byte-identical to before): --floor W,D,CUT, --tiles W,H, --proj N,
  --boss-z Z, --streaks d77|ring|none, --rim, --abyss DEPTH,GAIN, --boss-stats ...|max; refuses pictures over the
  engine limits; writes arena.json for the game code. Build command (final_area_fragment.json, the registry note,
  DATAARENA.dws header): `dw2_room.py arena work/out/final_area/DATAARENA --file DATAARENA --boss 206 --boss-stats max
  --exit 0=242:1 --floor 16,22,4 --tiles 6,5 --dist 7000 --proj 1066 --boss-z 1430 --streaks none --rim --abyss
  2600,0.10`: 768 x 640 picture, 30 tiles, .TFS 493,184 B, arrival (0, -1750), boss (0, 1430). Backup of the old
  export: scratchpad arena2x/backup_before_build/.
- **Boss:** HP / MP 9999, Off / Def / Spd / Brn 999, Bits 9999 (read back from memory, 0x8016FF94).
- **work/tools/g11_arena_patch_sources.py** (after g11_eyes; MOD_FIXES map-overlay mark): on screen 243 D77's
  texture rows 0-127 to VRAM (640, 0), the streak palette to (0, 486); 490 streaks on two rings fall each tick, drawn
  as added-light quads at org 0xffe, cut where the floor hides them (a per-streak table). DATAARENA.dws section 0xFE:
  after a script warp in, the camera pans to the boss (40 ticks), holds 20, comes back.
- **Runs:** the pan, the 2600-unit walk (he comes into view halfway), talk / battle framing, streaks falling in
  battle, win (789) and loss, 20.0 fps at 4x HD with 0 late frames. Sheet: work/out/final_area/built_arena/. Disc 0
  problems; imports KERNEL32 / msvcrt / SDL3 / USER32 [checked by me].
- **Balance (open for the user):** at the caps the boss beats a maxed MetalGreymon fighting on its own (lost after
  ~4 min with the boss at 4663 / 9999); with one full heal mid-fight it won in ~4 min. Off / Def ~800 would be the
  step down.

### 30.41 The Rift Chamber built: the jump, WaruMonzaemon's fight, the gate to the arena (2026-10-21) [agent; checked by me]

- **Files:** work/maps/CHAMBER.dws (new; SERVER1.dws unused now), work/maps/file_city_south.json (242 = "Rift
  Chamber", CHAMBERO as the variant for 765; WaruMonzaemon from Toy Town's record with HP 9999 / MP 8000 / Off 950 /
  Def 850 / Spd 800 / Brn 850, techniques 46-49: the `set` block in two places, the screen's npcs and the variant's
  copy), FCS01.dws (Enter? Yes: the Tamer's fall animation and sound from retail Toy Town's trap, a white flash, warp
  to 242:0), g11_rift_patch_sources.py (screens 241, 242), work/maps/final_chamber.json (the open gate's foot is
  step-on 62: a script warp to 243:0, so the arena's pan plays). Triggers: 765 WaruMonzaemon beaten, 766 entrance
  seen; per-visit pstats 0xDE / 0xDF.
- **Runs [agent; sheets checked by me]:** the jump (the name banner, the room fades in, the Tamer and partner drop
  in after 1.25 s); the entrance with all four boxes (he and the Tamer walk onto the duel plate between boxes 2 and
  3), a fight without fleeing; loss -> Jijimon's; win -> 765, his two boxes, he is removed, a white fade reloads the
  open look at arrival 1; the gate's foot -> 243 with the pan; the arena's exit -> arrival 1; the pad -> 239:3 at the
  rim; a return after a loss: "Back for more?" once per visit, the plate's centre starts the rematch, X at the gate's
  foot gives the sealed text; after 789 the open look, empty, calm music 0x16; an old save with 789 but no 765: he is
  absent and the gate lets the Tamer through; his purple recolour in the chamber; HUD normal. Disc 0 problems;
  imports KERNEL32 / msvcrt / SDL3 / USER32 [checked by me]. Sheets: work/out/final_area/built_chamber/.
- **Open:** difficulty (a capped Infermon on its own had him at 2200 / 9999 after ~3 min, still going; the win test
  lowered his HP); the landing / fall sounds not listened to; HD views not checked; after the win the partner appears
  200 units behind the Tamer (cosmetic).

### 30.42 Data Arena v2: a little darker, Diaboromon walks to the middle (2026-10-21) [agent; sheet checked by me]

- **dw2_room.py arena --dim F[,LIGHT]** (floor tiles, lower grid, baked streaks to F; rim halo / curtain to LIGHT,
  default (1 + F) / 2; without it byte-identical): 0.75 picked (0.85 barely shows, 0.65 murky; dim_compare.png).
- **His walk:** the record's home is the middle (--boss-z 0). Section 0xFE after a script warp in, first time: he is
  put at the far end (0, 1430) out of view, the camera goes to him, ENTITY_WALK_TO_WITH_CAMERA to the middle (walk
  animation at 1.5x, ~3.3 s), ENTITY_LOOK_AT_ENTITY the Tamer, hold, camera back; trigger 779 = seen (checked free).
  Later visits: he stands in the middle, a short look and back. Talk and battle in the middle (head in view, floor
  all round); win (9999 Bits, "data breaks apart", 789) and loss without a crash.
- Build command: `dw2_room.py arena work/out/final_area/DATAARENA --file DATAARENA --boss 206 --boss-stats max
  --exit 0=242:1 --floor 16,22,4 --tiles 6,5 --dist 7000 --proj 1066 --boss-z 0 --streaks none --rim --abyss
  2600,0.10 --dim 0.75`. Sheets: work/out/final_area/built_arena/v2/. Disc 0 problems, imports clean (agent).
- **Balance:** at the caps the boss beat a MetalGreymon with default techniques even with three heals; with its best
  techniques and one full heal it won in ~4 min.
- **Infermon's battle animations (the user, 2026-10-21):** "infermon always uses the same fighting emote no matter
  what move": under investigation (an agent, work/out/anim_fix/), fix after the chamber v2 build.

### 30.43 Rift Chamber v2: the way into the arena at the gate, up a low ramp (2026-10-21) [agent; checked by me]

- **The user:** "The entrance from warumanzemon to diaboromon is a bit too early. Shouldn't be on the stairs but
  further up" (and again with a screenshot of the old build).
- **final_chamber.json:** dais 0.12 m, the stairs a shallow ribbed ramp (DW1 draws characters at y = 0: on the old
  1 m dais the Tamer sank 19 of 29 px; now at most 2.3 px). Open look: ramp + dais walkable (other dais edges
  blocked); step-on 62 in the gate's opening (12 cells, 2 rows; the warp fires at the frame's front) -> script warp
  to 243:0 (the arena's walk scene plays). Sealed look: ramp + dais blocked, the sealed text at the ramp's foot.
  Arrivals: 1 on the dais in front of the gate, facing down (DATAARENA's exit 0 -> 242:1); 2 (new) at the plate's far
  edge facing the gate (the reload after the win). final_chamber.py: --stage, --checks, a path check.
- **Runs [agent; sheet checked by me]:** the climb into the gate after the win, the warp and the arena's scene, back
  to arrival 1 on the dais, the pad to 239:3, the sealed look (blocked climb, sealed text, rematch), the jump, the
  lines, win / loss. Sheets: work/out/final_area/built_chamber/v2/. Disc 0 problems; imports clean [checked by me].

### 30.44 Infermon's techniques all play one animation: the glTF builder lumps techniques (2026-10-21) [agent; findings checked by me]

- **How a technique picks its animation [V]:** the partner's equipped move is animation slot 0x2E + its tech
  position (BTL_setupQueuedMove battle_main.c:2393, BTL_startQueuedMove :2473, entityGetTechFromAnim utils2.c:326).
- **Cause [V]:** dw1_new_species.py's glTF branch (lines ~1197-1212) groups techniques whose template strike frames
  are within TIMING_SLACK = 3 (line 751); a group shares the first one's clip AND its template timing; the group's
  clip comes from clip_fit (wind-up only, among bs01 / ba01 / ba02). INFE: 7 of 10 techniques in one group (Kuwagamon's
  strikes at frames 2-8) -> slots 0x2E, 0x2F, 0x31, 0x32, 0x33, 0x35, 0x37 all bs01's rear-up (19 frames); 5 distinct
  animations for 11 techs (Kuwagamon: 10). KERA 4 of 8, DIAB / DIAX 8 of 14; TSUM one tech (rigid builder); DW2-based
  species not affected.
- **Fix (staged, not built):** species.json "tech_clips" ("TECH=CLIP[/spin=N][/strike=K],...", clip segments
  "105=fa01@300-420") via build_species_batch.py --tech-clips: each chosen technique gets its own template length /
  strike / root motion, an ease in and out of idle, geometric scale blending, a de-pop for one-key leg tucks (> 2x
  chained scale), spin N. Without tech_clips: byte-identical output for INFE / KERA / DIAB / VEEM. Infermon's
  proposal: Sonic Jab ba01 ram, Muscle Charge bv01, Wind Cutter ba02 0-20 + 1 turn, Spinning Shot ba02 + 2 turns,
  Poison Claw ba02 0-20, Danger Sting fe01, Green Trap ba02 50-76 stomp, Charm Perfume fe02, Poison Powder fa01
  300-420, Mass Morph bg01, finisher bs01 eased back. MMDs: INFE 301,092 B (max 393,216), KERA 149,514, DIAB 175,286
  (held pose kept), DIAX 173,844. Files: work/out/anim_fix/ (sheets; build_turn/ with the .fixed tools, diffs,
  species_json_changes.json, staging/). In-game preview on a patched scratch disc: hits on the same VBlanks, no crash.
- **Build turn:** check the tools' md5s, copy the .fixed tools, apply species_json_changes.json, back up the four
  species, `build_species_batch.py work/species/species.json work/extracted/dw2 work/dw1/disks/us work/dw1
  work/out/species --only INFE,KERA,DIAB,DIAX` (the DW2 folder is work/extracted/dw2; a full batch would change VEEM),
  cmp against staging, then g3_build + native_build (MMD sizes are in the file table).
- **Spinning Shot (the user: "seems broken"):** the proposal turned ba02's head-up tilted capsule twice about the
  vertical (it wobbled and stood on end from the battle camera), the turns ran into the leg unfold at the hit, and
  per-channel Euler blending near gimbal lock (pitch ~-89) flipped a leg for a frame. Fixed in the staged builder:
  rotations blended by quaternion slerp (_slerp_angles) for tech_clips slots; new spec options /roll=N, /flip=N,
  /during=A-B, /level=1. ba02 shrinking the upper legs to 2% (the feet become the capsule's spikes) is the glTF's own
  design. Recommended B: `0x09=70/strike=24/roll=3/during=8-27` (the capsule rolls 3 times about its own long axis,
  eased, done before the unfold); alternatives A (level, 2 flat turns), C (legs-out whirl), E (2 somersaults) in
  work/out/anim_fix/spinning_shot/. Staging rebuilt: INFE 303,138, KERA 150,034, DIAB 176,032, DIAX 174,588 B.
- Found: partner models are read from DW12NPC.BIN (g3_build.py 158-165), the DW12.BIN copies are never read [I];
  TSUM.MMD on the disc differs from work/out/species/TSUM (not looked into).

### 30.45 Built: a distinct animation per technique (INFE, KERA, DIAB, DIAX); Coelamon's shadows from 5 wins (2026-10-21) [agent; checked by me]

- The user picked B for Spinning Shot. work/tools/dw1_new_species.py and build_species_batch.py replaced with the
  fixed versions (tech_clips, slerp blending); species.json tech_clips for INFE / KERA / DIAB / DIAX; backups in
  work/out/species_backup/<STEM>_20261021_before_tech_clips; rebuilt with `--only INFE,KERA,DIAB,DIAX` (byte-identical
  to staging): INFE 303,138 B, KERA 150,034, DIAB 176,032 (squat kept in 0x06), DIAX 174,588.
- g11_shadows_patch_sources.py --triggers default 794 (5 wins); devmenu.c labels.
- **Runs [agent; sheet checked by me]:** all 11 Infermon slots distinct in battle, hits on the expected frames
  (projectiles a little later); the finisher; Keramon and Diaboromon techniques; the DIAX boss fight; both visions
  restore with 0 differences; the roof squat; shadows: none at 4 wins, moving at 5 wins noon, none at dusk. Disc 0
  problems; imports KERNEL32 / msvcrt / SDL3 / USER32 [checked by me]. Sheets: work/out/anim_fix/built/.
- Note: build native_build.py through PowerShell when Git Bash mangles the /mnt/c path.
- **Next:** the user wants the roof animation menacing (drafts: work/out/city_corruption/watcher/v2/); arena loot to
  the bank (research running); more life at 2-3 wins (ideas proposed: hide-and-seek Tsumemon, a following Tsumemon,
  the meat nibbler, Jijimon's line, bad-dream talk).

### 30.46 Research: battle drops lost after the mod's scripted fights; the Item Bank (2026-10-21) [agent]

- **Drops [V]:** battleStatsGainsAndDrops (battle_ui.c:176-189: DIGIMON_DATA[type].dropItem when dropChance >
  randomLimit(100); screen 0x8F never), the results box (battle_ui.c:298-304), spawnDroppedItems (item.c:2392) into
  DroppedItem DROPPED_ITEMS[11] (item.c:61; type 0xFF = free); picked up only while walking (checkItemPickup
  tamer.c:585, within 1 tile); changeMap clears them (clearDroppedItems, map.c:5462 decomp). A won story battle goes
  on with the next script op in the same frame, so the tower's WARP_TO after a win (and the chamber's) lose every
  drop (verified in a run); the Data Arena has no warp. Tower foes: every floor drops at least one stat chip;
  WaruMonzaemon an HP Chip 50 %; the boss Diaboromon (206) a Small Recovery 10 %.
- **Item Bank [V]:** ScriptState.smth[0x54..0xD3] (script.h:158), one count per item id 0-127, saved with the script
  state; 99 per item (keeperMoveStack computes 0x63 - count as uint8); the keeper is Agumon's counter on screen 211
  (CALL_ROUTINE 0x0B, script 171); no op or routine adds to it.
- **Plan (being built):** g11_bank_patch_sources.py: Digimon routine 13 = dw12BankDrops (item.c): each dropped item
  on the screen into the bank (skip at 99), pstat 0xFE = how many; scripts: @bank_drops (routine 13, then "The dropped
  items have been|added to the bank." when > 0) in TOWER.dws at @reset (after the rewards), CHAMBER.dws after his
  last line, DATAARENA.dws after the win text.

### 30.47 Built: battle drops to the Item Bank after the tower / chamber / arena fights (2026-10-21) [agent; checked by me]

- work/tools/g11_bank_patch_sources.py (g3_build.py right after g11_vision, always on): Digimon routine 13 =
  dw12BankDrops() (item.c; prototype item.h): every item lying on the screen into SCRIPT_STATE smth[0x54 + item] (max
  99; an item at 99 stays on the ground; item 0 counts), pstat 0xFE = how many; partner.c callDigimonRoutine case 13
  (adds retail case 10's missing break if the vision patch is absent). TOWER.dws (@reset, before the warp: all floors,
  first and repeat wins; outside tower_floors.py's markers), CHAMBER.dws (after WaruMonzaemon's two lines),
  DATAARENA.dws (after the win text): @bank_drops -> "The dropped items have been|added to the bank." (narrator)
  when > 0.
- **Runs [agent; sheet checked by me]:** floor 1 repeat win (Off. Chip + HP Chip banked), floor 2 first clear (after
  "Got 200 Bits!"), both at 99 (no line, lost), one at 99 (the other banked), chamber and arena (forced 100 % drop),
  arena chance 0 (no line), a normal wild battle's drop still on the ground and picked up, Agumon's keeper lists them.
  Disc 0 problems; imports KERNEL32 / msvcrt / SDL3 / USER32 [checked by me]. work/out/loot_bank/loot_bank_sheet.png.
- Test note: don't start the Data Arena fight with --section 5 (no talk target -> crash in startAnimation); a real
  talk works. Pressing Cross every 40 VBlanks in a fight stalls the partner (re-issued "Your Call!").
- **Open (the user):** both bosses should drop at 100 %, the item not chosen yet (proposed: Omnipotent from
  WaruMonzaemon via the chamber script, since type 70 is also Toy Town's; Chain melon from the boss copy 206).

### 30.48 The roof watcher v3: E1 in the scene, a swaying loop on the roof, X on the house's right side -> black, gone (2026-10-21) [agent; checked by me]

- **The user:** "E1 is good" (his victory animation, slot 0x0B, in the camera scene); then he stays on the roof
  "like C, just waving ... looping"; talking to the house from the right side: a black flash, and when it fades back
  he is gone.
- **Animation:** dw1_new_species.py `--anim-frames SLOT=FILE` (baked per-tick bone frames, loop closed, appended so
  other slots stay byte-identical; builds without the key byte-identical), build_species_batch.py passes species.json
  "anim_frames"; work/tools/dw1_roof_anims.py writes work/species/diab_roof_sway.frames.json (C's puppet sway as a
  seamless 80-tick loop, no head snap); DIAB slot 0x06 = the sway (the squat and held_poses removed;
  diab_squat_pose.json unused); DIAX untouched. Backup work/out/species_backup/DIAB_20261021_before_sway.
- **plaza.dws / rows:** he is on the roof from 9 wins (798) on every entrance until 788 / 789 (presence rows without
  "from", pstat 0xDB); the camera scene (camera up, E1, 3 s hold, camera back, then the sway out of view) once per
  appearance, only from the market / Green Gym (scene rows with from 112 / 180-203, pstat 0xDC; trigger 767 = shown);
  his talk id 0x0F; section 0x54 (the press-X band): fade to black (Digimon routine 14), unload him and his model, set
  788 and 767, fade back (routine 15; both added in g11_city_patch_sources.py: retail scripts only fade to white).
  A talk can't reach him on the roof (his record is over blocked house cells), so g9_maps.py got `coll_cells` (paints
  walkable cells only): value 84, three cells wide along the house's right wall on all 12 plaza versions; his record
  has HP 0 so his box never blocks. FCS01's purple vision and the F1 floors setter clear 788 and 767.
- **Runs [agent; sheet checked by me]:** crate house from the market (scene, sway, X -> black -> gone), dog house from
  the Green Gym, the floors reset brings him back with the scene, from Jijimon's house he is swaying without a scene,
  noon too. Disc 0 problems; imports KERNEL32 / msvcrt / SDL3 / USER32 [checked by me]. Pictures:
  work/out/city_corruption/watcher/v3/ (run folders ~420 MB, git-ignored, deletable).
- **Note:** from the normal follow camera only his claws over the roof's front edge show; he is whole only in the
  scene or from behind the house. At noon the plaza is at exactly 5 NPC species (201, 204, 121, 202, 146).

### 30.49 The roof scene v4: E1 flows into a breathing loop (no freeze) (2026-10-21) [agent; checked by me]

- **The user:** at the end of E1 "diaboromon kind of freezes up ... looks buggy"; wanted a smooth return or "the idle
  up and down breathing animation while in victory pose".
- DIAB slot 0x14: a 32-tick breathing loop whose first / last frame is exactly E1's last frame (slot 0x0B, 45 ticks),
  the victory pose as the middle of the breath, starting already in motion; generator dw1_roof_anims.py --breathe ->
  work/species/diab_victory_breathe.frames.json (regenerate if slot 0x0B ever changes); species.json DIAB anim_frames
  0x06 (sway) + 0x14. plaza.dws: E1, DELAY 44 (the switch exactly on E1's last frame: the script resumes in the same
  frame before animations tick), slot 0x14, DELAY 32, camera back (hold 3.8 s); the sway starts out of view. DIAB
  176,084 B; DIAX untouched. Backups: species_backup/DIAB_20261021_before_breathe, work/out/
  backup_g11_test_20261021_v3/.
- **Runs [agent; strip checked by me]:** per-frame shots through the hold: always moving, the switch continuous
  (switch_crate.png); v3 tests again on both houses. Disc 0 problems; imports clean [checked by me]. work/out/
  city_corruption/watcher/v4/.

### 30.50 Drafts: cosmetic ground details for 2-3 wins (2026-10-21) [agent, read-only]

- **The user:** 2-3 wins should get cosmetic, non-interactive things ("something on the ground ... adds to the
  theme"); the gameplay ideas were turned down.
- Drafts (work/out/city_corruption/stage23/, sheets per view, close-ups, GIFs; scripts/make.py redraws): (a) Tsumemon
  footprints trailing to the south / the crack, (b) eggshell bits, (c) rising green data motes, (d) wilted grass,
  (e) the market's circuit traces pulsing toward the south exit, (f) black data puddles with a green shimmer, (g) claw
  scratches, (h) pixel weeds. The agent's top 3: (a), (c), (e), with (b) as the cheap 2-win seed; (f) for a darker 3.
- Build approach: one patch source like the shadows / eyes (triggers 791 / 792, off at 789): a small 4-bit sheet
  uploaded at map load, screen-aligned sprites at picture coordinates just in front of the background (scratches at
  the wall's depth), ground colours from the live palette, glows additive. Free VRAM: plaza a 96 x 96 block at
  ~(674-697, 96-191) in page (640, 0), CLUT rows 7, 9-12, 15; market only a 24-texel strip (742-747) and rows 9, 10,
  13-15 (lean on line-drawn pulses); File City South the whole page (640, 0). Painting into backgrounds instead: 72
  picture files + HD tiles: not recommended.

### 30.51 Drafts: lines for the transformed residents; Elecmon's lights (2026-10-21) [agent, read-only]

- **The user:** give the Tsumemon / Keramon residents lines that remember who they were (like the market Soulmon /
  Ogremon); Elecmon-as-Keramon "Where did the lights go?" and his lights reverted.
- **Residents and their talks [V]:** Yuramon plaza rec 0 talk 5 (script 162 sec 5: sets 197 / 124, kept), Tanemon
  farmer small-farm plaza rec 6 talk 11 -> JUMP_TO_FILE 207 11 (daily Meat, kept after the new box; Palmon / Vegiemon
  versions are not remapped), market Tsunomon rec 4 talk 9 (hints), Elecmon market rec 5 talk 10 (sets 80, kept),
  Tokomon 218 rec 1 talk 6 (script 178; the starter gift kept), Tokomon 205 rec 2 talk 7 (script 165), Botamon 218
  rec 2 talk 7, Botamon 206 rec 0 talk 5 (script 166), Poyomon 211 rec 1 talk 6 (script 171), Punimon 216 rec 5 talk 7
  (script 176). 204 / 238 are opening screens (no lines needed).
- **Elecmon's lights [V]:** all in script 163 section 0xFE (SET_OBJ_VISIBILITY on trigger 218 + the hour, night = <7
  or >= 19): 0x35-0x38 lamp fittings (any hour), 0x39-0x3C their cones (night), 0x3D-0x40 the RESTAURANT neon (night,
  restaurant), 0x31/0x32 the clinic window (night, 236), 0x44-0x49 the sign lights (night, 235). The plaza's matching
  block (162 0xFE at 0x0388) is dead in retail (its hour test is always true). Revert: one #sub in market.dws making
  all five tests skip while 793 and !789 (variant B keeps the fittings as dead lamps).
- **Build plan:** #sub branches in plaza.dws, market.dws, jijimon_house.dws, jijimon_house2.dws; new overrides
  jijimon_room.dws (206), item_keeper.dws (211), item_shop.dws (216) (script ids 265-267, TRICUST 268-271). Proposed
  files, the line list (new_lines.json) and a font mock-up: work/out/city_corruption/lines/ (proposed/).

### 30.52 Built: data puddles and circuit pulses at 2-3 wins (2026-10-21) [agent; checked by me]

- **The user:** "I like the puddles ... I also liked the strips glowing effect" (not shells / weeds / footprints).
- work/tools/g11_details_patch_sources.py (stdlib only; g3_build.py right after g11_arena; MOD_FIXES map-overlay
  mark): at load on plaza / market / File City South screens a sprite sheet + CLUT rows, drawn each frame at the end
  of the map-overlay pass just in front of the background (characters, cut-outs, mist, HUD draw over them). Gates 791
  (2 wins) and 792 (3 wins and later), off at 789; FCS's crack puddle off from 796 (the crater look). Puddles: a dark
  subtractive body, a green rim shimmer, a sheen, a crawling glint (2 wins: under the Item Bank's gutter; 3 wins:
  bigger + the lake shore, a market trace end, the crack). Pulses: 2-px added-light strips along traced circuit lines
  toward the south exit (2 wins: a rare pulse ~10 s on 1 plaza / 3 market traces; 3 wins: a faint standing glow +
  pulses ~6 s on 4 plaza / 13 market traces). VRAM: plaza (675, 98), market (763, 4), FCS (641, 4); CLUT rows 9, 10 at
  y 486. Placements kept only where the version's picture matches the reference (thresholds mean <= 12, 95 % <= 40);
  three market traces hidden on the 12 versions with the south-west building; the gutter puddle hidden on 204.
- **Runs [agent; sheet checked by me]:** 1 win none; 2 / 3 wins as above on 168, 177, 180, 183, 192, 204, 239; dusk;
  4 and 7 wins at noon / night (with the mist); 789 none; 20 fps with 0 late frames (7 wins night ~40 % drawing, as
  the mist alone). Disc 0 problems; imports clean [checked by me]. work/out/city_corruption/stage23/built/ (runs/ 1.3
  GB, deletable). Knobs: GLOW / RARE (pulse brightness), PUDDLES heights. At noon the pulses are faint.
- **Next:** the lines (v2 texts in the scratchpad lines_v2/new_lines_v2.json) and Elecmon's lights (A: all off,
  B: the four fittings kept unlit; work/out/city_corruption/lines/elecmon_A_vs_B.png) wait for the user's A / B.

### 30.53 Plan: the Battle Tower opens at 70 prosperity with WaruMonzaemon's greeting by the market fountain (2026-10-22) [agent, drafts only]

- **The user:** the tower activates at 70 prosperity; WaruMonzaemon greets the Tamer by the fountain, says something
  vague that hints at his story, and leaves with "his spin move down".
- **Prosperity [V]:** pstat 0x01, recalculatePPandArena (main.c:3845: joined types 3-58 at level 3+, Rookies 1,
  Champions 2, Ultimates 3, Numemon / Sukamon / Nanimon 1; max 100), recomputed at load / save and added live by
  recruit scripts (58 ADD_TO_PSTAT 0x01); saved.
- **His animations [V]:** slot 0x2F (35 ticks) a spin whose root motion carries him ~525 units forward (anim.c:470-497
  writes root motion into the position); slot 0x30 (51 ticks) claws raised (his laugh). Retail never sinks him (Toy
  Town pops him UP from a box, script 145; the only below-floor drop is the pit fall, script 43: y +5000 in 5 ticks).
  Exit A (scripts only): the spin, then y +5000 in 5 ticks under a white flash, unloaded while white. Exit B: a code
  hook squashing his root's vertical scale to 0 during the spin ("drilling" in). Recommended A.
- **Gate:** triggers 717 greeting seen, 718 he waits this entry, 719 Jijimon's hint (717-720 free). FCS01 section 53:
  the door warps only with 717 or 790 (old saves), else "The door is shut tight." and the Tamer steps back. Tower
  lights off before: no cheap way (painted into the look pictures).
- **Scene:** market head (before SET_SCRIPT): UNSET 718; if pstat[0x01] >= 70 and !717 SET 718; overlay row
  [718] until 717, slot 6 (Megadramon's record), Toy Town's WaruMonzaemon (151 rec 0, type 70, normal colours) at
  (50, -800) (walkable on all 24 versions, in front of the fountain), follow mode 0 (PLAY_ANIMATION marks talk 0x0C's
  NPC busy, so mode 2 would restart his idle), talk 15. Section 0xFE: camera to him, laugh, the six boxes, the spin,
  the drop + white flash, unload, SET 717, fade back, camera back. Drafts and checks: scratchpad tower_activation/
  (market.dws, FCS01.dws, npc_overlay_row.json, optional jijimon_house.dws hint); pictures work/out/tower_activation/.

### 30.54 Built: lines for the transformed residents; Elecmon's lights off (variant B) (2026-10-22) [agent; sheet checked by me]

- **The user:** the Tsumemon "more longing to have their father there" ("he is waking up soon"), the Keramon "more
  creepy, but not too much or cringe"; approved v2 texts (scratchpad lines_v2/new_lines_v2.json, also in
  work/out/city_corruption/lines/proposed/). Lights: variant B by my default (the user didn't pick; A = delete the
  `(?!    BYTES 57 00 35 )` lookahead in market.dws).
- **Edits:** plaza.dws (Yuramon talk 5: retail 197 / 124 first, then her boxes; the farmer talk 11: boxes, then the
  retail Meat, skipped when 225 / 246), market.dws (Tsunomon talk 9: Tsumemon 790 / Keramon 793; Elecmon talk 10 from
  793, SET 80 kept; the lights #sub: from 793 until 789 skip cones, neon, clinic window, sign lights; fittings kept),
  jijimon_house.dws (Tokomon 793 with the retail gift while !56 !96 pstat 0x12 < 10; Botamon 790 except before 54),
  jijimon_house2.dws (Tokomon 793); new overrides jijimon_room.dws (206), item_keeper.dws (211), item_shop.dws (216)
  -> scripts 265-267 (TRICUST 268-271). Backups: work/out/backup_g11_test_20261022_before_lines/.
- **Runs [agent; sheet checked by me]:** every resident's new lines at its stage, functions kept (Meat 4 -> 7, the
  gift, 197 / 124, SET 80), Elecmon's lights unlit at 4 wins and back at 789, all retail again at 789.
  work/out/city_corruption/lines/built/lines_built_sheet.png. Disc 0 problems, imports clean (agent).

### 30.55 Built: the Battle Tower opens at 70 prosperity; WaruMonzaemon's greeting at the market fountain (2026-10-22) [agent; checked by me]

- **The user:** "He spins and goes down to the new area" (not sinking); Jijimon's hint: yes.
- **market.dws:** head: before SET_SCRIPT, 718 set when pstat[0x01] >= 70 and !717 (recomputed each entry); after
  Myotismon WaruMonzaemon (record 6) is placed and the head ends (no visitors that entry). Section 0xFE -> @waru_greet:
  from the meadow the Tamer and partner first step aside left (pstat 0xE0 via a second overlay row with from [239]);
  camera to him, both turn, his laugh (slot 0x30), the six lines; two spins (slot 0x2F) toward the path, then he runs
  out past the picture's bottom edge with the camera following; unload, SET 717, UNSET 718, camera back; empty
  section 0x0F (talk 15). Rows in file_city_south.json: slot 6, [718] until 717 (+ from [239], flag 0xE0).
- **FCS01 section 53:** the door opens with 717 or 790, else "The door is shut tight." and a walk back to (950, 750).
- **Jijimon's hint** (both houses, jijimon_house.dws and jijimon_house2.dws, trigger 719 once, from 50 prosperity until
  717): "Oh, and a stranger in a|big bear suit came by,|asking all about you." / "He laughed the whole time.|Hmm... I
  didn't care for|that laugh one bit."
- **F1 -> World row 7:** "Tower greeting seen yes/no (trigger 717)": toggling clears it to replay.
- **Engine notes [V by the agent]:** a finished scripted move restarts the entity's idle animation
  (tickScriptedMovement), so a rotation set in the same tick cancels a just-started animation: wait for the rotation
  to finish before PLAY_ANIMATION; walk targets on a cell edge can stop ~4 units short and hang a wait: use cell
  centres.
- **Runs [agent; strip checked by me]:** from the plaza and from the meadow, the replay toggle, below 70 (no greeting,
  door shut), an old save with 790 (door open), the hint once. The user's card: prosperity 100, 790 set, 717 clear ->
  the greeting plays on the next market entry. Disc 0 problems; imports KERNEL32 / msvcrt / SDL3 / USER32 [checked by
  me]. work/out/tower_activation/built/.

### 30.56 Plan v2: a staged tower opening at 55 / 60 / 70 prosperity (2026-10-25) [agent, drafts only]

- **The user:** the greeting had WaruMonzaemon by the fountain and the Tamer at the top of the market ("That doesn't
  work"). New design: 55 = a market greeting (friendly but ominous; under construction; the Tamer objects, he
  refuses) with a Drimogemon drilling at the market's bottom in the hedge path (the path closed until 60); 60 = File
  City South with no crack and the tower under construction, WaruMonzaemon outside it; 70 = the tower complete and
  open. A different greeting if he was met in Toy Town.
- **Toy Town [V]:** script 145 (Toy Mansion, screen 151) replays the box scene and battle while 270 is clear; only a
  win sets 270 (with the Gear); losing records nothing. Optional 349 (script 140: a Toy Town Digimon told a Monzaemon
  partner about him).
- **Drimogemon [V]:** Drill Tunnel's NPC (TUNN04 = screen 27 rec 0, type 158), digging loop slot 0x1C (script 28
  plays it on entry), sound PLAY_SOUND 08 01; at (-1150, -3300) in the path; the exit cells 36-48 x 85-86 blocked
  (SET_RECT_IMPASSABLE); talk 16 lines.
- **Plan:** WaruMonzaemon waits ~450 units in front of the entrance used (top (650, 3030) from the plaza, west
  (-2291, 604) from 109, east (2150, 456) from 9 / 10, meadow (-507, -2772) from 239; pstats 0xE0-0xE3 per entrance);
  laugh, lines (270 picks the "already met" version), 2 spins, runs down the path past Drimogemon (camera by fixed
  points: MOVE_CAMERA_TO_ENTITY computes its target once); sets 720. File City South: look 0 (base file FCSOUTH: no
  cracks, the tower under construction, a boarded door "The tower isn't finished.|The door is boarded up."); look 1
  becomes variant FCSOUTH1 on 628; WaruMonzaemon by the ramp's foot at 60-69; at 70 he runs up to the Tamer
  (ENTITY_WALK_TO_ENTITY), the 70 lines, walks into the door, 717 set. Triggers 717 tower opened, 718 greeting due,
  719 Jijimon's hint (now until 720), 720 market greeting seen, 627 path being dug (recomputed), 628 look 1
  (recomputed: 70+ or 717 or 790). Old saves with 790: everything open, no scenes. F1 rows: 717, 720, prosperity +-5.
- Drafts: scratchpad tower_activation/drafts_v2/ (scripts by pattern, gen_v2.py, registry.py, fcs_looks_patch.py,
  devmenu_patch.py); mock-ups work/out/tower_activation/v2/.

### 30.57 Plan v3: WaruMonzaemon waits by the fountain (talk starts the scene); the right Drimogemon (2026-10-25) [agent, drafts only]

- **The user's corrections:** he just stands by the fountain and the scene starts when the Tamer talks to him; no
  spinning; he can't walk past the digging Drimogemon, so he stays by the fountain until the path opens; the
  Drimogemon is Drill Tunnel's "Today we're digging" one (the one who later opens the tunnel to the savanna).
- **Drimogemon [V]:** TUNN03 = screen 26 rec 0, type 158, talk 5 = script 27 section 5 (sets 44, digging slot 0x1D,
  PLAY_SOUND 08 01 between boxes); the tunnel opens in TUNN09 (screen 32, script 32: "Hey, it'll be open soon!",
  three days later (353, pstat 0x1E >= 3) "The tunnel is open!", he joins the city: 238, +2 prosperity). The earlier
  pick (TUNN04, screen 27, slot 0x1C) was a different Drimogemon. Colours: purple fur, cream body (in-game check).
- **Plan v3:** WaruMonzaemon at (50, -800) (record 7, Ogremon's, skipped then; follow mode 2, range 1200, talk 15)
  from 55 until the path opens (60 / 790 / 717); first talk: laugh, the lines (270 = the met version), SET 720; later
  talks: "Come back when the city|has grown a little more.|It'll be ready by then."; from 60 he waits outside the
  unfinished tower. Drimogemon (record 6, Megadramon's; (-1150, -3300), rotation 0, talk 16): his Drill Tunnel lines
  + "This path goes all the|way down to the meadow." Triggers: 627 path dug (recomputed), 718 he's by the fountain
  (recomputed), 720 scene seen, 717 tower opened, 719 hint (until 720), 628 FCS look 1. Engine note: a scripted turn's
  end restarts the idle, so the laugh starts after the turn. Drafts: scratchpad tower_activation/drafts_v3/;
  mock-ups work/out/tower_activation/v2/ (market55_fountain*.gif / png, drimogemon_market*).
- **Open:** if prosperity jumps past 60 before the Tamer talks to him, the market introduction never plays (the FCS
  60 / 70 scenes still work).

### 30.58 Built: the staged tower opening (v3) (2026-10-25) [agent; checked by me]

- The user chose A (no fallback if prosperity jumps past 60 before the market talk). Applied: work/maps/market.dws,
  FCS01.dws, jijimon_house.dws, jijimon_house2.dws; file_city_south.json (overlay rows for WaruMonzaemon and the
  Drimogemon; screen 239's base = look 0, FCSOUTH1 = look 1 on 628), fc_south.json (WaruMonzaemon as record 1),
  new fc_south_look0.json; work/tools/fcs_looks/stages.py, tower.py, make.py (stage 0, the construction tower);
  work/out/fcs_looks/look0 (make.py 0); devmenu.c / devmenu_game.c (F1: Tower opened 717, Market greeting seen 720,
  prosperity +-5, Shift +-1). Backups: scratchpad tower_activation/backup_v3/.
- A generator bug (an anchor matched "section 53" inside a comment and dropped FCS01's section 52 / 53 headers) was
  found in the first build's runs and fixed; sections 52 / 53 are present [checked by me].
- **Runs [agent; sheets checked by me]:** below 55 the Drimogemon digging (slot 0x1D, sounds), the exit closed, his
  lines; Jijimon's hint at 50 once; 55 the fountain scene (both versions by 270), a second talk's short line, he
  stays; 60 the market without them, the path open, FCS look 0, him by the ramp, the boarded door; 70 look 1, the
  scene, into the door, 717, the door warps to 241; an old save with 790: all open, no scenes; the F1 rows. Disc 0
  problems; imports KERNEL32 / msvcrt / SDL3 / USER32 [checked by me]. work/out/tower_activation/built_v3/.
- **Not done:** HD tiles for File City South (none of its looks have any: the Real-ESRGAN x4 upscale was a GPU job).
  Not run: Ogremon visiting below 55 (the 0x0C animation quirk), the other 23 market versions in game, PS1.

### 30.59 F1: a sticky prosperity override and a "Tower story" stage row (2026-10-25) [agent; checked by me]

- **The user:** "I need to be able to modify my prosperity points through the F1 console"; the plain row snapped
  back (recalculatePPandArena recounts at load main.c:3463 and save main_menu.c:3996), and their card (790 set) opened
  everything (the old-save rule), so no scene showed.
- **Override:** pstat 0x0F = 0x80 | value while on (saved: pstats 0x00-0x22 are in the save's script state; 0x07-0x0F
  and 0x14 unused anywhere [agent]); a native_build.py EXACT_FIXES hook in recalculatePPandArena re-applies it after
  every recount; new games start with it off. F1 "Prosperity" row: Left / Right fix it (5, Shift 1), Enter recounts
  from the recruits. PS1 builds ignore it.
- **"Tower story" row (World row 10):** stages before 50 (45), 50 hint, 55 fountain (719 set), 60 path open / tower
  being built (720 set), 70 the opening (717 clear), open (from recruits, 717 / 719 / 720 set); every stage before
  "open" clears the floors (790-799). Tested from copies of the user's card. Native exe only (disc unchanged); imports
  clean [checked by me].
- **Open:** New Game crashes after the intro movie in the HD renderer's fill (GpuHd_Fill gpu_hd.c:2663 <- ClearImage <-
  initializeFramebuffer <- playMovie(1) on the New Game path, main.c:3818), being investigated.

### 30.60 Fixed: New Game crashed after the intro movie in the HD renderer (2026-10-25) [agent found; fix applied by me]

- **Symptom:** "The game crashes when trying to make a new save" = New Game: access violation in GpuHd_Fill's memset
  of s->bgn (gpu_hd.c) <- ClearImage <- initializeFramebuffer (main.c:3944) <- playMovie(1, 1) (main.c:3818).
- **Cause [V, agent's logged run]:** gpu_hd.c drop(i) memmoves the later surfaces down but never cleared the vacated
  last slot; GpuHd_Register reused that slot resetting only px, so the new surface shared the moved surface's bgc /
  bgn; dropping it (before ensure() allocated it) freed the live surface's buffers, and the next fill wrote to freed
  memory. The sequence: the movie's 1024 x 1 draw area registered into the stale slot; initializeFramebuffer's
  (0,0,320,240) dropped it (freeing the live buffers); ClearImage crashed. At 2x+ buffers are > 0.5 MB so the write
  faults at once. Since b082395 (2026-10-13, HD drawing / smooth backgrounds): every HD build; 1x is safe; the HD pack
  plays no part; the title's attract movie ending also crashed; probably the ending movie too.
- **Fix:** drop() memsets the vacated slot; GpuHd_Register memsets the new slot (no buffers until ensure()). Rebuilt
  g11_test's exe (imports clean); verified: New Game at 3x through both movies into the opening with Jijimon, no
  crash (scratchpad ngverify). The agent also checked loading a save, screen changes and the menu at 3x with the HD
  pack, and the attract movie.
- **g3_wipe (the play build) rebuilt with the fix (2026-10-25, the user's "ye"):** a first native_build fell back to
  the last disc's ELF (g11_test's: "warning: no work/out/g3_wipe/SLUS_010.32.elf") for the PS1 variable layout, so I
  put the old exe back and made g3_wipe's own ELF: under the build lock, work/dw1 cleaned, work/patches/g3_wipe.diff
  applied, `wsl_make_dw1.sh BUILD_DIR=build/us_g3w/psx/mwcc`: the PS-X EXE and all 15 overlays are byte-identical to
  the files on work/out/g3_wipe/g3_wipe.bin [V]; the ELF saved as work/out/g3_wipe/SLUS_010.32.elf; work/dw1 restored.
  Then native_build g3_wipe (no fallback warning; imports KERNEL32 / msvcrt / SDL3 / USER32). Tests: New Game at 3x
  through the movies into the opening, no crash; the user's g3_wipe card loads, walks the plaza. Backup of the old exe:
  work/out/backup_g3_wipe_exe_20261025/ (dw1_wrong_layout.exe is the discarded first try). Note: the native build now
  also carries today's native-side changes (the F1 rows, the prosperity override hook, gpu_hd.c), inactive without the
  mod's content.

### 30.61 Built v4: the original market hedge until 60, Drimogemon drilling into it; trailer stills (2026-10-26) [agent; checked by me]

- **The user:** Drimogemon was "digging in the already existing path"; put him between the arena and the hospital
  (spot C), "connected to the wall" (not drilling the air).
- **Retail market files as variants:** the 24 retail TWNBxx .MAP / .TFS are still on the disc at their sectors (only
  the file table was repointed to the path versions), so g9_maps.py's links take `"variants": [{"trigger": 627,
  "retail": true, "suffix": "O"}]`: new file-table rows TWNBxxO point at the retail sectors (g9_patch_sources.py
  ftable(); no new data; g3_build.py's read-back checks them); 24 more variant rows (map.c's picker works by screen
  id). Path and retail versions match in image counts, overlay pieces and NPC records (only exit 7 differs), so the
  overlay rows apply unchanged; the HD pack has the retail tiles. market.dws head sets 627 below 60 (not 790 / 717 /
  629); FCS01 section 51 sets 629 so a Tamer coming up from File City South below 60 (F1 only) gets the path version
  (retail exit 7 lands in the fountain). The exe grew ~1.5 KB (PS1 heap 0x12C80 -> 0x12680).
- **Drimogemon** at (-250, -3300), rotation 0, facing the bottom hedge between the water-tap block and the arena's
  corner post (the right end of the later path); his drill tip in the hedge's leaves (the hedge overlay sorts in
  front on some versions); line "This tunnel will go all|the way down to the meadow."
- **Runs [agent; trailer shot checked by me]:** below 55 hedge / no exit / his lines; 55 WaruMonzaemon; 60 the path,
  the exit; FCS -> market at stage 55 lands on the path; a 790 save. Disc 0 problems; imports clean [checked by me].
  work/out/tower_activation/v4/ (built_v4_tests.png, v4_spot_C_wall.png).
- **Trailer stills:** work/out/trailer/ (21 shots at 4x HD + 00_contact_sheet.png; 01 retaken for v4).

### 30.62 Built v5: the drill into the hedge, Drimogemon from 55, the hint at 55, the Tamer's emotes, no city puddles, the empty tower at 10 wins (2026-10-26) [agent; checked by me]

- **Drill over the leaves:** on the arena versions (184, 187, 192, 195, 199, 202) the arena's hedge piece sorts at OT
  slot 662 and his drill at 653-678. Fix: g11_city_patch_sources.py hooks renderDigimon to sort type 158 12 slots
  further back on screens 180-203 while 718 is set (the Tamer talking from behind stays in front); position
  (-250, -3350). Checked in game on 203 / 184 / 180 / 195 (v5/drill_in_hedge_v5.png) [sheet checked by me]. PS1
  behaviour of the OT bias inferred.
- **Drimogemon only with WaruMonzaemon** (718: 55 until 60); below 55 the hedge with nobody. **Jijimon's hint** at
  >= 55 (both houses). F1 "Tower story": before 55 (50, nobody), 55 (both + the hint), 60, 70, open.
- **Tamer emotes (retail pattern: play, wait 15-20 ticks, line, idle):** slot 0x07 (both arms thrown up, retail's
  "Stop!" gesture) on "Wait! You can't just dig|up the meadow like that!"; slot 0x01 (startled) on the met version's
  "WaruMonzaemon?! ...". All 20 slots: v5/emotes/.
- **Puddles:** only File City South's crack puddle remains (from 3 wins, off from 796); the circuit pulses stay.
- **Tower at 10 wins:** from 799 until 789 TOWER.dws's head doesn't place WaruMonzaemon (back after 789); a step-on
  disc (54) in the ring's middle: the Tamer: "WaruMonzaemon isn't here...|The ring is empty." / "The rift in the
  meadow...|Did he go down there?", once per entry, re-armed by a ring of 55 cells and each entry (unsaved pstat
  0xD3); g9_maps.py: new screens take `coll_cells`, inherited by their variants (BTOWER + 9 variants).
- Disc 0 problems; imports KERNEL32 / msvcrt / SDL3 / USER32 [checked by me]. Trailer shot 01 retaken.
  work/out/tower_activation/v5/.

## Appendix: handy numbers (US DW1)

- Agumon: type 3, file `AGUM.MMD` at sector `0xA0B`, `0x1194C` bytes, 36 sectors allocated.
  `ALLTIM` slot at sector `0x3B6 + 27 = 0x3D1`. Skeleton `SKELETON_GABUMON`, 22 bones.
- Partner texture in VRAM: (320, 384), 64 halfwords × 128 lines. CLUT at (16, 488).
- DW2 file tables in `SLUS_011.93`: LBA table at `0x33F94` (`s32 × 0xE5B`), sector table at
  `0x37900` (`u16 × 0xE5B`).

### 30.63 Data Arena v3, the stuck final fight, Chain melons, no circuit pulses (2026-10-26/27) [agent + me]
- **Stuck fight (verified):** CHAMBER.dws never reset pstat 0xFA after WaruMonzaemon's set-party battle; START_BATTLE
  had turned 0xFB into an entity id, so the arena's talk took btl.c's predefined path, Diaboromon was left out and got
  the flee bubble (the user: "The final boss is afraid to fight me"). Both scripts now reset 0xFA (map heads, after
  the fights), and the arena's talk sets its own party. A loss or flight was already covered (g9's
  `battle_party_reset`).
- **Camera:** `dw2_room.py arena --pitch 52 --dist 8000 --proj 952` (6 x 5 tiles, 493,184 B .TFS); in the talk the
  view goes 350 in front of him, the partner to (-500, -500), the Tamer back to (0, -850). Untested: talking to him
  from behind or the side.
- **Drops:** Chain melon = item 70 (0x46). DIAX's species row `"drop": [70, 100]` (g3_patch_sources.py honours it);
  WaruMonzaemon (type 70, shared with Toy Town) gets it from CHAMBER.dws, banked by @bank_drops. Both seen in runs.
- **Balance seen:** a maxed MetalGreymon (9999 / 999) beat the capped Diaboromon on auto with one heal, ~4.5 min.
- **Circuit pulses removed** (the user, 2026-10-27: "remove the strips"): g11_details_patch_sources.py's TRACES is
  empty (the centrelines kept as OLD_TRACES), groups with nothing to draw skip their upload (DW12_DET_USED), empty
  tables get one unused row. Only File City South's crack puddle is left.

### 30.64 Battle balance: partner Megas at the caps, the final boss harder (2026-10-27) [agent]
- **The user's design ("Yes, as described"):** a partner Mega (HerculesKabuterimon type 60, SaberLeomon 197, WarGreymon
  198, Diaboromon 204; only as ENTITY_TABLE[1]) deals x1.10 at Offense 999 and takes x0.90 at Defense 999; the final
  boss DIAX (206) deals x1.20. Not Megadramon (Ultimate), not the enemy Machinedramon, not DIAX as a Mega.
- **Code (work/tools/g11_balance_patch_sources.py, after g11_bank in g3_build.py):** BTL_calculateDamage (btl/
  battle_main.c) calls `dw12BalanceDamage` (item.c's end: main, always loaded) after its own result (finisher and
  random factors) and before its clamps; integer x * percent / 100 (rounds down), at least 1. Stats read: what the
  formula reads, `stats.base.off` / `stats.base.def` (the battle's values; buff techs raise them up to 999).
  Options `--mega`, `--gain 110`, `--guard 90`, `--boss 206:120`, `--off`; types from species.json's order. Factors in
  DW12_BALANCE[4] (gain, guard, boss type, boss %), pokeable for comparisons. BTL_REL.BIN 0x2349C -> 0x234BC (+32 B,
  still 71 sectors).
- **Covered:** every technique and finisher hit, a counter's own hits (queued moves), and a guarded melee hit's chip
  damage (BTL_tickAttackHits takes 10-30 % of BTL_calculateDamage). **Not covered:** poison ticks
  (BTL_tickStatusEffects: max HP %) and script damage (script_interp.c); a counter itself only redirects.
- **Native test log:** `DW1_DMG_LOG=1` prints each hit's damage before / after the factors with the stats
  (native_build.py MOD_FIXES -> test_hooks_game.c Native_LogDamage).
- **Verified (hidden runs, Data Arena, HP kept topped up by pokes):** every logged hit equals the factors exactly
  (WarGreymon Off/Def 999: 33/33; 998: 33/33; MetalGreymon: 32/32; boss factor poked to 100: 16/16). Per move means:
  WarGreymon's Off 999 vs 998 x1.11 / x1.15 (moves 0x06 / 0x07), damage taken at Def 999 vs 998 x0.88-0.91; the boss on
  MetalGreymon with vs without his factor x1.20-1.24; MetalGreymon's own damage unchanged.
- **Balance (the arena, auto battle, partner 9999 / 999, Diaboromon at the caps):** WarGreymon (techs 0x06, 0x07, 0x1B
  + finisher) won both samples without heals in 2.8 and 3.2 min (half / a third of its HP left); MetalGreymon (0x1D,
  0x19, 0x06 + finisher) lost without a heal, lost with one heal at 2.7 min, won with one heal at 2.1 min (3.3 min)
  and with two heals (6.2 min). Before this, one sample won with one heal (4.5 min).

### 30.65 The bosses harder: Diaboromon 15000 HP and three techniques, WaruMonzaemon at the caps (2026-10-27) [agent]
- **The user:** "seems a bit too easy... maybe they need more powerful moves", "how about we win with about 5 items",
  "Diaboromon should use ice statue, buster dive and poison claw", "Or we give him 15000 HP instead of 9999".
- **Move data (US MOVE_DATA; read with the JP-only `#if` row skipped: reading both rows shifts every later tech by
  one, as dw1_evo_data.py notes) [verified in item.c, and each status seen in the runs right after that move's hit]:**
  Ice Statue 0x11 power 424, MP 62 (x3 in battle), ranged, stun 38 %; Buster Dive 0x2F power 500, MP 86, ranged,
  confusion 14 %; Poison Claw 0x25 power 62, MP 17, melee, accuracy 60, poison 40 %. WaruMonzaemon's: Megaton Punch
  0x2E 320 (stun 9 %), Buster Dive 0x2F, Muscle Charge 0x29 (a buff), Thunder Justice 0x08 586 (stun 32 %).
- **Diaboromon (DATAARENA, type 206 only):** his own tech list (species.json DIAX "techs", dw1_new_species.py
  `--techs`): slots 0x2E-0x30 = Ice Statue, Buster Dive, Poison Claw (Poison Claw on the ba01 claw swing, clip 60);
  the partner Diaboromon (DIAB, 204) keeps the proposal's list. His record (dw2_room.py arena, new options
  `--boss-moves 46,47,48,255 --boss-prios 25,45,30,0`; `--boss-stats` now checks the record's int16 ranges): HP 15000,
  MP 9999, Off / Def / Spd / Brn 999, 9999 Bits; slot 3 empty with weight 0 (a weighted empty slot makes the boss idle
  in a charge-up, BTL_selectEnemyMove). [verified: the battle log loads techs 0x11 0x2F 0x25 for him, HP 15000/15000,
  and his hits are only those three]
- **Poison Claw for type 206 (g11_balance_patch_sources.py `--anchor`, default 206:10):** BTL_checkTechCompatibility
  looks the attacker's template type up (getOriginalType: 26, SkullGreymon, for DIAB and DIAX) in the effect's
  {type, bone, x, y, z} list; Poison Claw's has no 26, so the tech was cancelled (animation, no effect, no hit). Chosen:
  game code (b), not a list row (a): a row for 26 in EFEDAT.EFE would also give it to SkullGreymon and DIAB (the list is
  keyed on the template type) and means moving data inside the effect block; the code fallback keys on the entity's
  real type (206), so 26 and 204 behave exactly as before. When the list has no row, `dw12TechAnchor` (item.c) returns
  DW12_TECH_ANCHOR {206, bone 10, 0, 0, 0} instead of cancelling; poking its type to -2 gives the retail behaviour.
  [verified: with the type poked to -2 his Poison Claw swings did nothing (no effect, no damage); with the fallback the
  effect shows and hits (59-66 before factors) and poisons] **Limit [verified by efe_disasm.py and stills]:** Poison
  Claw's own script places its visual (a pale swirl ring) at the user's root bone (`BTL_setTransformToSourceBone 0`),
  not at the anchor: stills with anchor bones 10, 0 and 16 are identical. Putting it on his claw would need a copied,
  edited effect script; the anchor matters for the hit setup and for any other tech without a row for him.
- **15000 HP shown in full:** the enemy HP number (BTL_renderEnemyHPBars: drawEntityText, 4 digits, a 4-entry buffer)
  is now `dw12DrawEnemyHP` (utils2.c): a 5-digit field 7 px further left, so under 10000 nothing moves (no leading
  zeros). [verified: 3x stills "15000" at the fight's start and "9614" mid-fight, in place over the bar] Other 9999
  assumptions checked [code read]: the bar (currentHP * 50 / base.hp), the AI's HP ratios (/5, *100 /) and the poison
  tick are int32 maths; the 9999 caps in item.c / game_menu.c are the partner's; battle_ui.c's are VS mode; the
  per-hit damage cap 9999 is unchanged. The number shows as in retail (Select toggles it on, or for a while after hits).
- **Rift Chamber WaruMonzaemon (screen 242 only):** the registry record (file_city_south.json, both looks) at the caps
  (HP / MP 9999, Off / Def / Spd / Brn 999), weights 15 / 35 / 5 / 45 (Megaton Punch / Buster Dive / Muscle Charge /
  Thunder Justice; retail 40 / 20 / 10 / 30); Toy Town's record (screen 151) untouched.
- **Balance hook additions (DW12_BALANCE_X, pokeable):** `--boss-guard 206:90` (he takes x0.90) and `--screen-boss
  242:70:55` (WaruMonzaemon deals x0.55 on screen 242 only; at the caps with factor 100 he needed 5-7 Large
  Recoveries). Both now the defaults (g3_build passes no options).
- **Poison [verified, [poison] log]:** a tick takes 1 / 2 / 3 % of max HP (99 / 199 / 299 on a 9999 partner), about
  every 290 VBlanks (100 battle ticks), the first about 290 VBlanks after the hit, until cured or the battle ends:
  about 2400 HP a minute if left alone.
- **Measured (hidden native runs, g11_test; partner HP / MP 9999, Off / Def / Spd / Brn 999, auto battle; items as a
  player would use them: a Large Recovery (+5000) when HP less pending damage falls under 4000, a status item 5 s
  after a poisoning, an MP item when MP falls under 350; samples by DW1_BATTLE_SEED):**
  - WarGreymon (Infinity Burn, Meltdown, Pulse Laser + finisher) vs Diaboromon, final settings, 8 samples: 8 wins,
    items 6 6 4 8 5 6 2 5 (mean 5.3; 1-3 Large Recoveries, 1-4 status, 0-1 MP), 3.4-5.3 min. Without the x0.90
    guard: mean 3.9 (1-7). Weights 20 / 45 / 35 without guard: 1-6 (4 samples).
  - MetalGreymon (DG Dimension, All Range Beam, Infinity Burn + finisher) vs Diaboromon, final settings, 3 samples:
    wins after 7.6-9.4 min with 23-25 items (10-12 Large Recoveries, 7-10 status, 4-5 MP).
  - MetalGreymon vs WaruMonzaemon (chamber), 3 samples per factor (Large Recoveries; all items incl. MP): 100: 5-7
    (6-9); 70: 4 (5-6); 60: 3-4 (4-6); 55: 3 3 3 (4-5); 50: 2-3 (3-5). Kept 55; wins in 4.3-5.1 min.
  - The final disc and exe reproduce two of the WarGreymon samples and one chamber sample exactly.
- **Native test aids (work/native/game/test_hooks_game.c, env):** DW1_HEAL_AT=T[,AMOUNT], DW1_CURE=DELAY,
  DW1_MP_AT=T[,AMOUNT], DW1_BATTLE_SEED=N, and with DW1_BTL_LOG or those: [status] starts / ends, [hp] every 600
  VBlanks, [battle] summary; DW1_DMG_LOG also logs poison ticks ([poison], native_build.py MOD_FIXES).
- **Build [verified]:** g11_test disc 0 problems; exe 792576 B (387 sectors, unchanged); BTL_REL.BIN 0x234BC ->
  0x234D8 (still 71 sectors); native exe imports KERNEL32 / msvcrt / SDL3 / USER32; work/dw1 clean afterwards.
  Stills: work/out/final_area/boss_v65/.

### 30.66 Fixed: NPCs sliding across the screen during the screen-change sweep (2026-10-27) [agent]

- **The user's report:** "when in the transition between file city main down to the market, a betamon flies across
  the screen" (g11_play, mid-playthrough).
- **Cause [V]:** the market's resident Betamon (record 2, type 128, talk 7; placed by the retail head when the
  fountain stands, trigger 204, and no shop is built yet, 231 / 245 / 233 / 247; any hour, any tower stage) is
  moved by retail script 163's section 0xFE from his home spot (225, -143), inside the fountain, to the stall corner:
  `ENTITY_MOVE_TO 07 (-1232, 2903) speed 10`, ending at (-1370, 3201) (tickEntityMoveTo overshoots by one step, the
  vanilla build too). On the PS1 that ran under the black of the screen change; the native sweep (§20 / native_build.py
  dw12StartSweep) shows the new screen at once, so the slide was seen. Not our overlay rows, not the port.
- **The same pattern [V]:** load-time slides in retail 0xFE sections: Drill Tunnel (TUNN09, script 32, trigger 353 +
  pstat 0x1E >= 3: Drimogemon, 5 steps), Misty Trees (MIST05, script 115, trigger 147: Cherrymon, 3 steps), Secret
  Beach Cave (OGRE10, script 136, trigger 224: Shellmon, 2 steps), Treasure Hunt (ROOM14, script 169, 178 / 179:
  Drimogemon, 5 steps), the plaza's post-game "I'm back!" scene (script 162, 50 and not 43: the partner, 5 steps),
  OMOC03 (script 140: 1 step, harmless). Map heads (section 0x100) have no moves. Load-time walks (scripts 145, 159,
  180) are scenes and stay as they are.
- **Fix (general, native only) [V]:** native_build.py MOD_FIXES + MOVE_SLIDE_HELPER on script_interp.c's
  tickScriptedMovement: a slide (types 8 / 9 ENTITY_MOVE_TO(_ENTITY), 0xe ENTITY_MOVE_TO_AXIS; not the camera ones,
  not walks) that ticks while a screen-change sweep runs (dw12SweepRunning: walking exits and script warps that sweep)
  is ticked to its end in that tick with the game's own tick function, so the end spot is retail's exactly
  (checked against the vanilla build on all five). Moves started after the sweep (talks, step-ons, scenes; the Rift
  Chamber's drop after its DELAY 25) are untouched (checked: no [slide] line there). DW1_SLIDE_LOG=1 logs each one.
  The market.dws one-step #sub of the first fix was taken out again (one mechanism).
- **Test aids:** test_hooks `--npc`, `--poke`, `--peek`, `--show-trigger`; DW1_SLIDE_LOG.
- Pictures: work/out/city_corruption/betamon_fix/ (betamon_before_after.png, load_slides_before_after.png).

### 30.67 Fixed: Birdramon's destinations, an unused screen's night palette; the menu's Digimon icon is retail (2026-10-27) [me + agent]

- **Birdramon's menu (the user's screenshot: no place names, only "1000") [V]:** two bugs. The names are the area
  names, centred in 24 characters with leading full-width spaces; the play exe still had the unset `adv` in drawString2
  (§ maze text, EXACT_FIXES), so the first space moved each name off the box. With that fixed (g11_test), "Great Canyon
  Top Area" ran into its price, which code 0x1b puts at 160 px ("Great Canyon Top A1000"). g11_textfix_patch_sources.py
  gives calculateBirdramonMenuStrings (US) its own names in BIRDRA_TRANSPORT_TARGETS' order: "Great Canyon" (the
  area's other screens' name), Gear Savanna, Ancient Dino Region, Freezeland, Misty Trees, Beetle Land. Checked in a
  hidden run on a copy of the play save with all six unlocked: names and prices clear, the cursor redraws rows fine.
  (MWCC takes declarations only at a block's start: the table sits in its own block.)
- **Screen 21 (MIHA03) noise at dusk / night [V, agent; fix checked by me]:** MIHA03.TFS has one palette, the only
  day/night screen with fewer than three; setupMap sets MAP_CLUTS only for the screen's own, so [1] / [2] kept the
  last screen's pointers into GENERAL_BUFFER (now the new map's data) and updateTimeOfDay loaded texel bytes as the
  palette. The screen is unused (no exit, WARP_TO or teleport leads there; MIHA05 replaced it), so only the test
  menu's warp list reaches it; the PS1 would do the same [inferred]. native_build.py EXACT_FIXES: a screen with fewer
  than three palettes uses its first for the others. Runs: 21 at 12:00 / 17:00 / 01:00 draws in day colours, screen
  20 at night keeps its night palette.
- **The game menu's DIGIMON icon (the user: "icon broken") [V]:** the retail picture. MENU_OPTIONS[2] is a fixed
  sprite (u 0x28, v 0xc0 of page 896,256, CLUT row 509) from ETCDAT/FI_INFO.TIM; decoded from the retail disc it is
  the same white shape with dark marks the menu draws (both frames), in the vanilla build too. Offered: a clearer icon.
- **The plaza dock at night in HD (the user: "whamon visually glitched") [V, agent; checked by me]:** Whamon's model
  is retail (the brown dome, the vanilla build draws it the same). The bug: with trigger 224 the dock's right-end
  overlay piece (instance 5, 40x64, CLUT row 480) was drawn as the night water under it, a dark block over the dock
  and the Tamer's legs, only in HD at night. gpu_hd.c overlay_cutout judges whether an overlay repeats the tiles under
  it (8x8 block means within 2 steps, 60 %); at night the dark dock and water look alike (24 of 39 blocks while the
  piece scrolled in), and the verdict is kept. Now an overlay on the time-of-day palette (row 480) is judged in its day
  colours (row 481, setupMap's palette 0) for both sides: the dock 5 of 39 (own art). Checks: HD night fixed (with
  the HD pack too), HD noon and 1x unchanged, market 183 and Native Forest 0 at night HD = 1x. Open: the "re-judge
  only on a bigger view" rule can still lock a wrong verdict from a partial view; 4-bit overlays (row 486) still
  compared in night colours.

### 30.68 Fixed: DemiDevimon's wings held still in walks and runs (2026-10-28) [me]
- **The user: "demidevimons wings are always just stretched out like this when running".** [V, measured on the built
  model with dw1_anim's engine port] DemiDevimon's walks (0x02 walk, 0x03 slow walk, 0x04 run, 0x23/0x24 battle walks)
  retarget Patamon's with the plain limb mapping: its two feet chains take Patamon's legs, but its six loose root-level
  meshes (two wings, the two smaller wing pieces behind them, two horns) have no match, so they kept the idle's first
  pose (rotation range 0 in all five slots; the idle, its own DW2 clip, swings the big wings up to ~1800 units).
  Patamon's own ear-wings hardly move in its run (100-290 units) anyway.
- **Fix: `flap_by_dw2`** (standard_moveset.json, `{species: [slots]}`; dw1_new_species.py): in those template slots
  the loose parts (root-level meshes the slot's mapping leaves unmapped, the body = the biggest of them) move as in
  the species' own idle, kept on the body (each part's rotation and offset relative to the body in the idle, applied
  to the walk's body), one idle cycle per loop. Only DemiDevimon (0xd9), its five walk slots. Other species unchanged
  (the key is opt-in; nothing else runs).
- **Shipped as a splice, not a full rebuild:** a full rebuild of DemiDevimon also re-encodes every other slot with
  the builder as it is now, and since its 2026-10-16 build `close_loop` (§29.13) came in: its forever loops 0x13
  (unhappy), 0x17, 0x18 and 0x19 (flagged scold) are one-way tilts, which in the old build keep tipping further every
  cycle (renders over two cycles: a slow tumble in the game, where 0x13 plays until the mood changes), and with
  close_loop the linear ramp cancels the tilt (nearly still: audit 0.75 -> 0.07 x Patamon on 0x19, 1.67 -> 0.28 on
  0x13). Neither is right, so the walks alone went in: `species_slot_splice.py` (new) put the five walk slots of the
  fixed build into the 2026-10-16 model; the other 50 slots are byte-identical (checked slot by slot). The model is
  100,460 B, 108 B over the PS1 partner buffer (0x18800); fine on the native port (NATIVE_MODEL_ROOM, §29.13; Infermon
  is 303 KB). DEMI.json keeps the old report plus "spliced".
- **Checks:** engine-port renders (work/out/previews/demiwing: the run flaps like the idle, wings stay on the body);
  species_anim_audit: nothing frozen or missing; g11_test disc + exe rebuilt (the exe must be rebuilt with every disc
  whose layout moves: DW12_TEX_SECTOR and the MMD offsets are compiled in; the first run with yesterday's exe crashed
  in loadDigimonTexture), the user's save (copy) loads, DemiDevimon runs with its wings changing pose frame to frame.
- **Open:** every DW2 species built 2026-10-16 still has drifting forever loops (0x13 / 0x17-0x19), and a rebuild
  would flatten the one-way ones as above. A proper fix loops only the template's loop section (or goes there and
  back) instead of ramping the gap; to raise with the user. A full rebuild of DEMI would currently undo the splice's
  "keep the old gestures".

### 30.69 Fixed: DemiDevimon silent when refusing food and in its unhappy gesture (2026-10-28) [me]
- **The user: "demidevimon also has no sound for anger or refuse. etc".** [V sound.c / anim.c] An animation's sound op
  plays bank << 8 | note; bank 3 is the partner's VLALL voices, bank 4 its VBALL cries (`stats.current.vabId` = 4),
  loaded by loadPartnerSounds from DIGIMON_VLALL_SOUND_ID / DIGIMON_VBALL_SOUND_ID (G3 gives a new type its
  template's: DemiDevimon 0x01 / 0x1b, Patamon's; both load for type 195). Every retail partner's banks answer the
  same notes (VLALL 0x30-0x34, VBALL 0x35-0x37; read from the disc's VHB headers), with fixed meanings: 0x30 sleepy,
  0x31 happy / praised, 0x32 scolded or angry, 0x33 refusing, 0x34 hungry / toilet / whining.
  - Retail use (types 1-65): refuse 0x0D has a voice in 58 of 64 (0x333 in 49), the unhappy gesture 0x07 in 44 of
    64, the scold 0x0C in 62 of 64.
  - DemiDevimon's refuse is Biyomon's (template_slot_donors_by_dw2), which has only a plain sound effect (0x134; Biyomon
    is one of the six without a voice); its unhappy gesture is Kokatorimon's, the same (0x102). Its scold is Patamon's
    and has its cry (0x437 twice).
- **Fix: `sounds_by_dw2`** (standard_moveset.json, dw1_new_species.py: extra sound cues per species and slot):
  DemiDevimon 0x07 + 0x332 (angry) at frame 8, 0x0D + 0x333 (refusing) at frame 10. Shipped by inserting the two ops
  into the current model's slots (decode, insert, encode; every other slot byte-identical, the two slots' pose and key
  data unchanged), not by a rebuild (§30.68: a rebuild re-encodes everything at the bigger model's precision step).
  100,468 B.
- **Checked in game** (g11_test, the user's save copy, a key-on log: native/sdk/libsnd.c now prints each
  SsUtKeyOnV under DW1_SND_LOG): with happiness -60 the unhappy gesture plays vab 3 note 0x32 (each time it comes up,
  about every 300 VBlanks); the happy gesture before it played 0x31; a scold (`--partner N:4`) played vab 4 note 0x37
  twice. The refuse cue was not triggered in game (feeding needs the item menu); same bank, a note the bank has.
- **Other new species without a voice where most retail partners have one:** refuse: Candlemon; unhappy gesture:
  Crabmon, Kiwimon, Apemon, WarGreymon, Keramon (voice_census, scratch). Not changed; to raise with the user.

### 30.70 Grey Lord's Mansion dinner: the partner's glide is the sweep (fixed by §30.66); the Tamer is out of view in retail too (2026-10-28) [me]
- **The user (g11_play, screenshot of "Want to enter a match?"):** "this scene is broken": "cant see the character,
  my digimon (devimon) glides across the screen in the beghining". Room, art and HD (pack) checked first: retail art
  (the open door on the right is in the 1x art), the mod does not touch screen 224 or script 183 (text only).
- **[V] The chain:** Myotismon's rescue (script 63, screen 66 CHKA01, talk 5 with the Meat fridge key 0x7A) ends with
  `WARP_TO e0 00 3c`: screen 224 (YAKA26, head 0xE0 sets script 183 and Myotismon, type 177) and section 0x3C on
  arrival. Its first commands are slides, `ENTITY_MOVE_TO fd (276, -1057) 6` and `fc (-688, 481) 6` (tickEntityMoveTo:
  no walk animation; the two share MOVE_TO_DELTA_*), run while the screen changes: on the PS1 under the black, here
  under the sweep, which shows the new room at once. The user's g11_play exe (built 10-27 14:24) predates §30.66's
  load-slide fix (script_interp.c has no dw12SweepRunning); g11_test has it.
- **Checked on g11_test with the user's save** (card copy of 01:29, before the rescue: trigger 128 clear; the full
  inventory poked to hold the key, `--section 5` on screen 66, Cross through the talk): `[slide] VBlank 2373: screen
  224, movement type 8, script id 253 / 252: 8 ticks at once, at its end`, Devimon already in place when the room
  shows. The rebuild of g11_play brings it.
- **The Tamer:** he ends at (397, -1031) (the target plus tickEntityMoveTo's one-step overshoot, as in the vanilla
  build per §30.66), the seat nearest the fixed camera, right of the picture: out of view in retail too [inferred:
  the same code and positions; not run on retail]. He speaks off-screen ("Yum, yum."). Making him visible would mean
  moving his spot in script 183 (a mod change to a retail scene); asked the user. Moving him by --poke at the dinner
  did not work (his position data's address from screen 52 is not the one after the map change; offset of location
  in PositionData is +116).

### 30.71 A game started mid-rebuild: old exe on the new disc, no door worked (2026-10-28) [me]
- **What happened [V, file times]:** the user quit at 03:27; the background rebuild of g11_play started (disc, then
  exe), the PC slept, and the disc image was written at 13:26:23, the exe at 13:27:24. The user started the game at
  13:25:20, with the old exe (10-27 14:24); mkpsxiso rewrote the .bin in place under it, and native_build moved the
  running exe aside (dw1.exe.old-132716). The old exe's compiled-in file table no longer matched the disc (DEMI.MMD
  one sector bigger, §30.68, shifts everything after it): after Mt. Infinity no exit worked and the autopilot's screen
  drew black with stray background pieces (the user's screenshot). No save was written (card1 still 03:27:24).
- **The new pair checked:** the user's 03:27 save on the new exe + disc: loads, exits work (205 -> 206, plaza 172 ->
  211), no crash.
- **Guard:** native_play.py (both launchers) refuses to start a build while g3_build's lock names it
  (owner.txt "<disc name> pid ...") or while its disc .bin is newer than its exe ("being rebuilt right now: try again
  in a few minutes"); a --disc override skips it. Tested on throwaway copies (exe newer: starts; disc newer: refuses;
  lock by g11_play: refuses; lock by g11_test: starts); none of the 12 existing builds is blocked.

### 30.72 Jijimon stays in his house; MetalGreymon's WarGreymon upgrade (2026-10-28) [me]
- **Jijimon (the user, screenshot of him in File City South: "jijimon shouldnt be here at all"; asked: "Stay in his
  house", his city speech dropped):** §27.5's move undone. FCS01.dws: the head no longer places him (trigger 50),
  section 5 (his lifted talk + the city speech, trigger 770) removed; fc_south.json keeps his NPC record 0 (unplaced:
  WaruMonzaemon stays record 1). jijimon_house.dws: always places him; the two edits that left him out of the save
  machine's first use (0x55) and "You woke up..." (0x14) after trigger 50 removed (the residents' tower lines stay).
  Screen 205 (jijimon_house2.dws) always placed him. Checked on g11_test with the user's post-game save (trigger 50,
  770 set): screen 218 has him (type 117, talk 5; his talk: "The city's prosperity rate is currently 72."), screen
  239 has no NPC.
- **MetalGreymon's upgrade (PLAN.md, asked 2026-10-16; the user, 2026-10-28: "Build it now"):** new override for
  screen 223 (ROOM19, Greymon's bigger house, where the retail head places MetalGreymon, type 179, record 2, from
  trigger 50), work/maps/greymon_house.dws -> script 268. He is talked to through the Cross tile in front of him
  (trigger 84: section 0x54, his retail nickname game; his record's talk 7 has no section, verified on the map).
  Section 0x54 first: STORE_DIGIMON_TYPE 0xFE; WarGreymon (198): "{partner} is already as strong as he can get!",
  then the nickname game; Greymon / MetalGreymon / SkullGreymon (5, 12, 26) with MetalGreymon in the chart (trigger
  524 = 512 + 12, setDigimonRaised): "Would you like me to upgrade {partner}?" Yes / No; Yes: FADEOUT_HUD, pstat 0xFE
  = 198, CALL_DIGIMON_ROUTINE 10 (EVOLUTION_TARGET = pstat 0xFE, partner state 13), DELAY 570, the Tamer: "Wow, it
  turned into WarGreymon!" (as retail script 156's MetalMamemon); No: "Come back any time."; without 524: "Have you
  ever raised your partner into a MetalGreymon?" / "Please come back once you have done that."; any other partner:
  "Come back once you have a Digimon with 'Greymon' in its name.", then the nickname game. Free and repeatable.
  Script 168 cannot be lifted whole (its sections 0xA / 0xB are data that decode as a JUMP_AND_LINK that cannot
  move), so the override's other sections are JUMP_TO_FILE 168 <section> and only 0x54 is lifted (#lift).
- **Checked (g11_test, the user's save of 14:12: SkullGreymon, 524 clear):** without 524 the two "raise one first"
  boxes; with 524 (--trigger) the question, the menu, Yes -> the evolution scene (SkullGreymon -> WarGreymon, type 198
  from VBlank ~3100), back in the room with the HUD and walking (Tamer state 0); talking again: the WarGreymon line,
  then "Let's see." (the nickname). The Tamer's closing line was not caught on a screenshot (the test's Cross
  presses ran through it). The user's save has 524 clear: their SkullGreymon gets the "raise one first" lines.

### 30.73 Fixed: old music under the credits (a reverb loop and two stuck notes) (2026-10-28) [agent; reviewed by me]
- **The user:** "the sound after beating machindramon and looking at the credits are broken"; asked how: "Crackles or
  stutters" and "Wrong sound playing".
- **The path [V, agent]:** script 192 section 0x33 (screens 236 / 237, BGM 0x1C looping): CALL_ROUTINE 34, the
  goodbyes, CALL_ROUTINE 35 (the ENDI overlay); script op 53 sets MAIN_STATE = 3; main: cleanupGame, finalizeMusic,
  playMovie(3) (EDR.STR). Reproduced on a copy of the user's save (--warp 1500:236:0 --section 1800:0x33, --wav,
  DW1_SND_LOG) and compared against EDR's XA audio decoded independently (Python, xadec.c's ADPCM and resampling).
- **Cause 1, sdk/spu.c [V, agent]:** CdInit sets SPUCNT to 0xC001 (reverb master enable, bit 7, off) while the
  music's reverb depth stays up; our SPU stopped only the reverb's writes, so its frozen work area kept playing: the
  residual repeated every 18496 frames (419.4 ms = DW1's Studio B area, 0x4840 B, at 22.05 kHz; autocorrelation
  0.95), RMS ~2400 against the movie's ~1100. Also in my poke test's WAV. Fix: reverb output only while bit 7 is set
  (the buffer address still advances). [I] that real hardware gates the output too (the agent recalls Mednafen doing
  so; not checked); retail cannot have played a 0.42 s loop louder than its credits.
- **Cause 2, sdk/libsnd.c [V, agent]:** the library queues key offs (_svm_okof) for its tick (_SsVmFlush);
  finalizeMusic calls SsSeqStop then SsEnd at once, and our tick runs only at the VBlank, so the music's last two
  notes (voices 0 and 1, E4) never stopped (_svm_okof1 = 3 during the credits; a ~328 Hz tone for 115 s). Fix: SsEnd
  sends what is queued (snd__SsVmFlush) first. Both causes hit every movie that follows music (OP1 / OP2 attract, ED2).
- **Checked [agent]:** a separate build (credits_test: g11_play's patch, the new sdk): _svm_okof1 = 0, EDR's 114.9 s
  identical to the reference decode sample for sample, 3447 frames in 6889 VBlanks, OP1 after it, no crash; real-time
  pacing with --hd 3 and the HD pack: the game thread idle 67-90 %, the XA queue steady (3200-5400 frames). Not
  checked: the sound card's queue in a visible window (hidden runs open no audio device). Reviewed the two diffs (me).
- **2026-10-28, later (the user: "skull greymon should also be able to do it the first time"):** a SkullGreymon
  partner gets the offer without MetalGreymon in the chart (`IF pstat[0xFE] == 26 or trigger(524)`); a Greymon still
  needs 524. Checked on g11_test with the user's save (524 clear): the question and the Yes / No menu.

### 30.74 Battle Tower rewards: stats x10 (HP / MP x100), Bits 5,000 + 2,000 a floor, techniques at 25 % (2026-10-28) [me]
- **The user:** "the stats received when clearing the battle tower should be 10x. Currently I got 1 stat in each when
  clearing floor 3. It should be 10 in each, but 100 in hp and mp"; "the bits rewarded from the battletower (not from
  the fight itself but as a reward) should be 5k and increasing by 2k each floor"; "a larger chance of learning moves
  in the tower ... Let's make it 25%".
- **Stats [V decomp]:** battle_ui.c battleStatsGainsAndDrops: per stat, if the strongest enemy's stat >= the
  partner's, ceil(enemy x STAT_GAIN_ENEMY_FACTORS[enemies - 1] / (partner x 10)), else a chance of 1 by that ratio;
  then a stat still at 0 gets 1 by a chance from the fight (damage taken, hits, blocks). HP is in single points
  (INITIAL_COMBAT_STATS[0][0] goes to base.hp). Now (g11_balance_patch_sources.py battle_ui_c, screen 241 only, the
  tower's ring and its floors' arena versions): gains x10, HP / MP x100; the results box prints them in 3 digits there
  (convertValueToDigits keeps the first N characters: 100 in 2 showed "10"); the count-up takes 10 at a time while 20
  or more are left (else 240 ticks of its sound per floor; other battles' gains stay under 20).
- **Techniques:** battleMoveLearning: MOVE_LEARN_CHANCES[move][the partner's specialty slot it matches] (retail
  9-40 % for the first specialty, 6-30 % the second, 0-22 % the third, 0 = never that way); in the tower at least
  25 %, a 0 stays 0, higher ones stay higher.
- **Bits:** TOWER.dws's first-clear bonus 5,000 on floor 1, +2,000 a floor (floor 10: 23,000; the user guessed 25k
  for the top: asked); pstat 0xD6 (free: no retail or mod script uses it) holds it in thousands for "Got {04D6},000 Bits!".
- **Checked on g11_test, the user's save:** floor 3 (pstat 0xD7 = 1, 0xD8 = 3, trigger 776 = its arena version: without
  it the ring is empty and the "fight" ends at once with nothing; earlier tests here did the same), a 5,000-VBlank
  fight: the results box "+100 +100 +20 +10 +10 +10", counted into HP 4573 -> 4673, MP 7274 -> 7374, Off 538 -> 558,
  Def 525 -> 535; "Floor 3 cleared! The next floor is open.", "Got 9,000 Bits!", the drops to the bank, trigger 792
  set. The learning floor was not caught (no technique learned in that fight; one random draw).

### 30.75 HD tiles for the mod's new screens (2026-10-28) [agent; checked by me]
- **The user:** "the resolution on the new background we made in the meadows are quite low" (screenshot of File City
  South at 3x with the pack). None of the mod's added map files had tiles in the HD pack (§30.58 "Not done").
- **Made [agent]:** the 18 map files the g11_play G9 manifest adds with no pack tiles: FCSOUTH, FCSOUTH1-4, BTOWER and
  its 9 versions (two tile sets: BTOWER / A-D and P / AP-DP), CHAMBER, CHAMBERO, DATAARENA; 378 tiles, 218 different.
  Skipped: TRISHOP (retail tiles), TWNA02-13 and ROOM10 (only .MAP replaced), the market paths (merged before),
  TWNB01O-24O (aliases). `hd_tiles.py extract --g9` handles only replaced files (added screens have empty MAP_ENTRIES
  names), so a scratch driver (scratchpad hdnew/newmaps_extract.py) called its extract_map unchanged. Same settings as
  the main pack (checked by re-running a market map: the tool's defaults --tile 128 --pad 16 match its stored output
  within 1; NATIVE_PORT_PLAN.md's "256-texel pieces" is wrong): RealESRGAN_x4plus on the GPU, grain 0.7 / restore 1.5,
  pack at 4x. 2 min in all. Small pack: work/out/hd/newmaps_20261028_pack (110 MB); logs beside it.
- **Checked [agent]:** DW1_HD_DEBUG at 3x with the small pack only, each walk paired with a picture-less control pack:
  every tile loaded found (meadow looks 0-4: 20/20 each; tower sets 20/20; chamber 23/24 both looks, the 24th, a dark
  corner, never entered VRAM; arena 30/30), no load failures. Before / after shots: work/out/hd/newmaps_20261028_shots.
- **To do (me):** merge into the main pack after the lag investigation that is using it:
  `py -3.11 -P -E work/tools/hd_tiles.py merge work/out/hd/pack work/out/hd/newmaps_20261028_pack` (dry run on an
  index copy: 218 new tiles). The running game is unaffected (it reads the index at start).
- **Found, not fixed [agent]:** gpu_hd.c's DW1_HD_DEBUG miss log reads past its 64-entry logged[] after 64 different
  misses (debug only); mz.sh always sets DW1_SCRIPT_LOG (the game tests only that it exists: every run logs scripts);
  the chamber's own overlay pieces are not in the piece pack (hd_pieces.py has no --g9).
- **2026-10-28, later: the meadow redone from clean sources, then merged [me].** The user: "But the market tiles look
  sharper." Why [V, measured on the 1x pictures]: the market is retail pre-rendered art (leaf shapes); the meadow's
  ground is synthesised grass noise (kitbash fills), its shadows soft blobs, and every look is that base shrunk to
  75 % (the higher camera, make.py zoom_screen) and refitted to 256 colours with dithering; an upscale of that keeps
  the blur and the dither. New: work/tools/fcs_looks/hd_looks.py (prep: the base before the zoom and each look's day
  target before the palette fit; the GPU upscale; compose: the look's colours, the base's fine detail from its upscale
  shrunk after the upscale, the stage's new surfaces and the zoom's padding from the look's own upscale, both with the
  main pack's grain step (without it the model smoothed whole 128-texel squares of grass flat), and the look's 1x local
  colour put back). Pictures: work/out/hd/newmaps_20261028_shots (fcs1_bushes / fcs1_grass compare at 4x,
  meadow_first_vs_clean in game at 3x, day and night): the bushes keep their leaves, the grass its texture; in game a
  modest step up (the base art itself is the limit). Merged into work/out/hd/pack (index backup
  pack_index_backup_20261028.txt): the clean meadow pack first (100 tiles), then the agent's pack (118: tower, chamber,
  arena; its meadow tiles skipped, the same hashes). The pack now: 6247 tiles of 251 maps; a 3x walk on 239 and 241
  with DW1_HD_DEBUG: no missing picture. Next for the meadow (asked the user, "cool"): its ground and bush shadows
  rebuilt from real retail art pieces (previews first).

### 30.76 Fixed: lag at time-of-day changes and evolutions (HD); the day palette after an evolution (2026-10-28) [agent + me]
- **The user:** "the game lags when changing from day to evening ... Change in light basically", "Also digivolving".
- **Cause [V, agent, per-frame timer]:** gpu_hd.c rebuilt every smooth background page whole (8 tile + 2 overlay pages
  at 3x, recoloured through the HD pack) on every write to a map palette: the day change uploads row 480 on each of 26
  frames (the colours change ~6 times), the evolution fade (fadeoutCLUT1) rows 480-486 on each of 32: 70-110 ms a
  frame against 50.
- **Fix [agent], gpu_hd.c only:** a palette-only write flags the page (pal_check) and it is rebuilt only if its colours
  differ from its snapshot (Page.pal); pages are made lazily in 16 x 16-texel blocks, only those a queued primitive
  can sample (page_span, made[], make_rect, page_reset); the per-pixel float code untouched (x87). Measured: dusk
  14.4 -> 20.4 fps real time (median frame 85-88 -> 11-15 ms), evolution fade 11.5 -> 20.3 fps; pictures identical
  in 56 compared shots (dusk, night, morning, a 4-screen walk, random play, 1x), a self-check build found 0 samples
  from unmade blocks in ~665 M.
- **Review [agent]:** no serious bug (a fuzz of draw_tri's stepping against page_span: 0 of 3.5 M rows outside); three
  small ones fixed by me: art_rect now says whether it painted and the smooth copy fills in when an evicted picture
  can't be loaded again (was: the block marked made with old pixels); overlay notes from before new map images
  dropped also with the art off (else every palette write rebuilt that page); _Static_assert(NBLK <= 16) for made[].
- **The day palette after an evolution [V decomp]:** fadeoutCLUT1 fades rows 480 and 484-486 and uploads 480-486 from
  a stack buffer whose rows 481-483 it never fills (retail never draws with them), so VRAM's row 481 is garbage until
  the next map load; §30.67's day-colour judging (map_texel) read it, so after an evolution some overlays changed
  look (the agent: the plaza's house corner). Now gpu_hd keeps a copy of row 481 from setupMap's own load (a
  256 x 1 upload at (0, 481), LoadClut, seen in GpuHd_Refresh) and judges from it. Checked on g11_test, screen 172
  at 3x with the pack, an evolution into WarGreymon: the house corner identical before and after (lag fix alone:
  25 % of its pixels changed); before the evolution the builds are identical.
- g11_test exe rebuilt (0 warnings in gpu_hd.c; imports KERNEL32 / msvcrt / SDL3 / USER32). Not checked: the visible
  window's frame pacing by eye.

### 30.77 WarGreymon's own movement (drafts, 2026-10-28) [me]
- The user: "Walking animation of wargraymon is a bit weird looking due to his wide stance", "redo wargraymon with
  better animations that actually fit him. Perhaps make our own movement?" (chose: our own walks, techs fitted to
  each move, idle, care gestures). work/tools/dw1_warg_anims.py writes frames files (dw1_roof_anims.Rig: turns and
  two-bone leg IK on the built model's skeleton): idle 0x00, battle idle 0x21, walk 0x02, slow walk 0x03, run 0x04,
  battle walks 0x23 / 0x24; legs under him (ankles 72 units out; DW2's stance: 116), the planted foot fixed against the
  file's root track (MetalGreymon's distance per loop: 500 / 500 / 1000), bob, sway, hips / chest counter-turn, arm
  swing. dw1_new_species.py --slot-frames SLOT=FILE (species.json "slot_frames") puts a baked animation in place of a
  template slot (its sound cues re-timed, its own root track), "tech_template_by_dw2" lets chosen techs use the
  template's own animation. Previews: work/out/previews/warg/ (warg_walk_old_vs_new.gif: "walk is awesome";
  warg_run_old_vs_new.gif). The run: "a bit robotic ... lean forwards a little bit?": its extra lean had the wrong
  sign (8 degrees backwards; the low battle walk too): now 24-32 degrees forward, rocking 4 more on each landing, the
  arms trailing the legs by 0.06 of a cycle, the head held up against most of the lean; the walk unchanged.
  Not built into the game yet.
- **Built in (the user: "rebuild with this run"):** species.json WARG "slot_frames" for 0x00 / 0x01 (idle), 0x02 / 0x03
  / 0x04, 0x21 (battle idle, gauntlets raised), 0x23 / 0x24 (frames files in work/species/warg_*.frames.json; idles
  given a still root track: the builder wants one when the length differs from the template's). Shipped by
  species_slot_splice.py (fixed: slot 0's animation must stay the file's first, AnimBlock.parse / the game read the
  table size from it) from a build at --max-mmd 0x80000 (precision x1) into the 10-16 model: the 8 slots new, the 47
  others byte-identical; 106,074 B (over the PS1 buffer, native room); height 622 / radius 150 from the new idle (were
  597 / 205). dw1_src_edit.edit retries a refused write (Windows "Permission denied" on a decomp source, twice today).
  Checked on g11_test with the user's save (partner WarGreymon): the plaza, following the Tamer walking and running
  (anims 2 / 4), standing in the narrow stance; tower floor 1: the battle idle, moves, a fire technique, no crash.
- **2026-10-29: the run's sway (the user: "add some sway to his run to make it more alive"):** Gait "roll" (the
  body rolls toward the planted foot with the sway, the head rolling most of it back), run sway 6 -> 16 units, roll
  7 degrees, more hip / chest turn; the battle run sway 12, roll 5. Posing reads DW2's idle from
  work/out/species_ref/WARG (the 10-16 build; out/species/WARG now carries these files' idle). Not built in yet.
- **Tech previews:** scratch tech_gifs.py -> work/out/previews/warg/techs/<n>_<name>.gif (the body with its root
  motion; effects are the battle code's). The user: "the buster dive can be so much better". dw1_warg_anims.py
  buster_dive (slot 0x32): MetalGreymon's 47-frame timing kept (the wind-up creeping back to frame 21, the lunge
  ~500 units over 22-25, the cries at 3 / 25, a step at 43: the file's length = the template's, so the builder keeps
  its root records and sounds): a crouch with the arms drawn back, a charging shake, the launch into a horizontal
  dive (raised 150-170, tipped 78-82 degrees) with both gauntlets thrust ahead, two turns of a drill spin about his
  length through the hit (Great Tornado), the flip back upright, a landing crouch, eased from / into the battle
  stance over 4 frames. Preview: buster_dive_old_vs_new.gif. Not built in yet.
- **Care gestures:** measured: the arms go high in 0x05 happy (80 degrees above horizontal), 0x08 eat 57, 0x0A toilet
  84 (an arm straight up mid-squat: the user's "arms straight up (like when pooping)"), 0x0D refuse 52, 0x0C scold 39,
  0x1B 43, 0x1C 61; all of them (Andromon's, retargeted) start and end in DW2's wide stance, which jumps against the
  new narrow idle: to be redone as his own gestures.
- **2026-10-29: his own care, mood and script gestures (drafts) [me]:** dw1_warg_anims.py GESTURES (keyframed body
  parameters on his walking stance: crouch, lean / yaw / roll of the upper body about the hips, sway, foot placement
  and lifts by IK, arm directions, shrug, head pitch / yaw / roll; aim_arm turns each arm about its length so its
  shield faces out, aim_point left that roll to chance) for 20 slots at their current lengths and loop modes:
  0x05 happy (fist pumps, hops), 0x07 unhappy, 0x08 eat (the bite at frame 11, when the game removes the food),
  0x0A toilet (a squat, gauntlets on the knees; was an arm straight up), 0x0B praise, 0x0C scold, 0x0D refuse, the
  condition loops 0x0E-0x13, 0x19 sulk, 0x15 getting up, 0x16 a fired-up nod (scripts 149 / 70), 0x17 dizzy (script
  180: "What happened?"), 0x18 ready, 0x1B pushing (the boulder scene), 0x1C jabs. Highest arm now 33 degrees above
  level (the fist pumps; was 84 in the toilet). One-shots ease from / into the standing idle; still root; the slots'
  sound cues re-timed by the builder. Preview: work/out/previews/warg/gestures_new.gif. Not built in yet.
- **2026-10-29: the run's legs; his stance squared (the user: "the running animaion is still odd. Legs moves to
  circular. Also pooping animation still points one arm upwards which breaks the character"):**
  - The run: the swing foot rose 125 units on a half circle under the hip (smoothstep forward, sine up). His thigh is
    short (119 units to a 185 shin), so the knee came up past the hip for it every step: a pedal stroke. Now
    RUN_SWING_Z / _LIFT / _PITCH (Hermite curves that keep moving through their keys): the heel rises for the
    toe-off (push 15 degrees, the tip of the foot kept on the ground), the heel kicks up behind him first (lift 85
    at 30% of the swing), the thigh swings through with the shin folded, the shin reaches ahead low, the foot lands
    moving back at the ground's speed. Thigh swing now -0..61 degrees (was up to 83 with the knee past the hip).
    Quicker steps for the same speed: 14 ticks / 700 units a cycle (was 20 / 1000; 2.9 steps a second), crouch 6,
    bob 10. Gait "phase" delays the cycle 2 ticks so the feet land on the template's footstep sounds as the builder
    re-times them (frames 4 / 14 of 21 -> 2 / 9 of 14). Battle run the same way (lift 75, push 12).
  - The "arm" up in the squat: DW2's idle (the pose everything starts from) is a fighting stance turned to his
    right: hips 23 degrees, shoulders 31; his right shoulder plate (bone 13, the arm's joint) sat 12 degrees higher
    and further back than the left. Leaning into the squat it stood up behind him like a raised arm, the Brave
    Shield's halves (bones 6 / 7) swinging out level behind him with it (seen from 8 directions from above:
    work/out/previews/warg/check/toilet3_grid.png vs toilet5_grid.png). base_pose now squares him to the way he moves
    (the body about the pelvis, the chest against the hips, the head kept looking ahead: hips 0.2, shoulders 0.2
    degrees) and mirrors the shoulder plates; gestures turn the back shield's halves and the shoulder plates back
    against 80% of the lean ("tuck"; getting up from his front: 0; leaning in to push, the near plate had stood out
    behind his head edge-on, a bar). The toilet leans 16-18 degrees (was 22-26). Every file changes with the
    squared stance (walks, idles, gestures, Buster Dive); scratch frames f5. Previews: warg_run_v3_old_vs_new.gif,
    warg_walk_squared_old_vs_new.gif, gestures_v2.gif. Not built in yet.
- **2026-10-29: gliding feet; built in (the user, with a screenshot of the toilet's raised arm in g11_play: "his poop
  animation is still fucked ... There is no need for him to lift his arms dude"; "When standing idle and having to
  poop (maybe other times as well?) his feet are gliding when standing still"):** the game still had the template's
  care animations (the new gestures were drafts). Measured (scratch foot_slide.py: each ankle's travel over the
  ground while down, root motion included): in g11_play the shared condition loop (0x0E-0x12: sick, hungry, needs the
  toilet, sleepy, tired) slid each foot 33-40 units back and forth every loop (62-84 per loop), the moods up to 170
  (0x07), the toilet 90-100. The drafts: feet planted (under 4 units over a gesture), except the toilet's squat (the
  feet slid 38 out: now each steps out lifted, one after the other, and back), getting up (the feet slid on the
  ground: now steps; and no ease in from standing, it starts lying down), needs the toilet (the feet 24 in from the
  idle's, a jump when the game switches: now where the idle has them, knees in), the Buster Dive (the feet slid from
  the battle stance into the dive's own and back, and with the template's root motion: the wind-up creeps him back
  30 units, the landing carries him 27 on; 117-137 units. Now the planted feet stay where the battle stance has them
  against that root motion, landing ahead where the stance has them at the end).
  - Built: species.json WARG slot_frames for all 29 slots (0x00-0x04, the 20 gestures 0x05-0x1C, 0x21 / 0x23 / 0x24,
    0x32); a build at --max-mmd 0x80000 (scratch build6), spliced into the 10-28 model (previous: scratch WARG_1028).
    That build gives him 4 tech slots where the game's model has 9 (techs 5 6 7 46 47 40 24 27 79), so the Buster
    Dive went in by species_slot_splice.py's new SLOT=FILE form (the frames file encoded over the base's own slot,
    its root motion and sounds kept). All 29 slots decode back to their files within 1 degree / 2.2 units. 120,936 B.
    WARG.json: radius 147, condition_fx -646 (was still -621 from DW2's idle's height: the bubble sat 25 low).
  - Checked on g11_test with the user's save (card of 18:39, in the house, screen 205; PARTNER_PARA at 0x80154FD0 in
    this build's layout: poopLevel +0x18, poopingTimer +0x20 for --poke): his need came by itself (anim 0x10 from
    VBlank 1300, feet still across the shots), the squat 0x0A at 2500 (gauntlets low, no arm up), the poop, 0x0C
    after; outdoors (screens 172 / 192) the run 0x04 loops its 14 frames following the Tamer, the walk 0x02 between.
    No crash. g11_play rebuilt after (saves backed up first).
  - The user, 2026-10-31, after playing the rebuilt g11_play: "looks great".
- **2026-10-31: Tremar as a ground punch; Terra Force in place of Power Crane (the user, after the tech GIFs: "Tremor
  should be a hit to the ground. Replace powercrane with a really good move. Let's say a new custom move like the
  others we added previously to the other selection screen. rest good"):**
  - Tremar (slot 0x33, dw1_warg_anims.py TECH_GESTURES "tremor", keyframed like the gestures): its EFE (tech 40)
    starts the quake at frame 23 (tick_0e18: ls32[0] == 23). A crouch, a leap (165 up) with the right gauntlet drawn
    back about level, down onto the left knee driving the gauntlet into the ground at 23, a recoil, the feet stepping
    back into the battle stance, lifted and done before the last 4 frames' blend (feet glide 4-6 units over the move).
  - Terra Force (WarGreymon's own DW2 signature attack, skill 56): new_techs.json id **112**, taking over High Electro
    Shocker's id (in no Digimon's list; ids 122-127 are all used, more would change the save's learned-tech field).
    Stats: power 400, MP 80, Fire, range 2, accuracy 85. WarGreymon's list (g4_proposal.json): Power Crane 0x18 ->
    0x70, same slot 0x34 (a save with Power Crane equipped now has Terra Force there).
    - g6_patch_sources.py: REUSABLE ids (110, 112); a taken-over id's MOVE_DATA row and name replaced in place (US
      rows: the JP-only #if row skipped); its EFE block after the 122+ ones in DW12.BIN (efe.c mapping); evolution
      learns it like the 122+ ones; **loading a save learns the species' dw12 techs it lacks** (his list changed
      after he evolved). Id 112 lies in the finishers' range (0x3a-0x70): BTL_isMoveUsable refused it [verified: test
      run, the partner only used Tremar], so all 35 finisher tests (battle, arena, versus, evolution, partner setup;
      five forms, counted per file) leave the taken-over ids out.
    - dw2_fx_efe.py: part "skip" / "ticks"; parts spawned before the fire frame (pre-fire, the controller's transform
      set at the anchor first: unset, the ball gathered at one spot whatever the anchor said); a projectile spawned
      before the fire frame waits at the anchor until then. The six older blocks stay byte-identical (checked).
    - Parts: the ball (cast1, size 1.6) as a projectile from frame 3, gathering over his head (anchor type 12 bone 0,
      850 up) and thrown at 26; the burst (hit1, size 2.5) on the target. DW2's green aura (cast2) left out: no room
      (block 0x4ca0 of 0x5000). Animation (TECH_GESTURES "terra_force", Power Crane's 41 frames): both arms raised to
      hold it, the throw at 26, the follow-through; feet planted.
    - Verified on g11_test (tower floor 1, user's save, --moves 0x34): the partner uses it, the ball gathers over his
      raised gauntlets, flies, hits (1172 shown), no crash. Previews: work/out/previews/warg/terra_force_ingame.gif,
      tremor_ingame.gif, tremor_old_vs_new.gif. Not in g11_play yet. Not checked: the tech chart page 2 (the build
      lists 7 techs on it).
  - The user: "awesome". g11_play rebuilt 2026-10-31 18:08 (saves backed up to work/out/backup_g11_play_20261031_1805);
    imports KERNEL32 / msvcrt / SDL3 / USER32. Loading the user's save there: learnedMoves (PARTNER_ENTITY + 0x58)
    word 3 = 0xFC010000, bit 16 = id 112 set by the load hook (the save was written by a build without it), bits
    26-31 = ids 122-127; no crash. The 9 compiler warnings of the rebuild are all in retail decomp code (missing
    returns, sequence points, the evolution chart loop), none in the patched lines.

### 30.78 The Mega Cup (2026-10-31, planning)
The user: "Seems like warGraymon cant attend the arena. MAybe it's due to his mega status? Let's add a mega tournament."
- **Why no cup [verified, dget.c + script 213]:** DW1 has no Mega level (WarGreymon is level 5, MetalGreymon's).
  Each cup's record (script 213 section 0xA, `getCupDataJumpTable(10, cup)`: entry 0 the info text, 1 requirements
  {recruits needed, wins, kind}, 2 the "fair" list, 3 the eligible types, 4 the recruit list) lists the partner types
  that may enter (`tournamentCheckEligible`); the 23 cups' lists stop at type 66, so none of the new Digimon
  (180-206) can enter any cup. A cup is 8 Digimon, three rounds: `STD_tournamentMain(arg)`, arg[0] the cup, arg[1-7]
  the opponents' types; `STD_initializeOpponent` scales stats by the cup's base and the opponent's level (3 x1, 4 x2,
  5 x2.5).
- **The user's choices:** contenders: the four Megas in the retail data (Machinedramon 115, MetalEtemon 65,
  Phoenixmon 59, HerculesKabuterimon 60), ours (WarGreymon, SaberLeomon, Diaboromon) and three new from DW2:
  MetalGarurumon (DW2 0xc4), Seraphimon (0xd6), Magnadramon (0xeb) ("We need 9-10 megas in total then"). Entry:
  the four raisable Megas (WarGreymon, SaberLeomon, Phoenixmon, HerculesKabuterimon). Opens after Machinedramon is
  beaten. Prize: Bits and a rare item. And the new Digimon added to the original cups that fit them.
- **Draft builds (scratch megas/):** MetalGarurumon on Garurumon (22): 23 bones, 89 KB, height 397; Seraphimon on
  Angemon (20): 31 bones, 115 KB, height 652; Magnadramon on Megadramon (54): 30 bones, 106 KB, height 512 (all at
  --max-mmd 0x80000, 4 techs). dw1_new_species.py --name now renames a DW2 Digimon too (DW2's "M?Garurumon": a
  glyph for "Metal"); build_species_batch passes species.json "name" for DW2 species; dw2_model.py export makes file
  names from such names safely. DW2 colours MetalGarurumon purple (not the anime's steel blue). Previews:
  work/out/previews/megas/dw2_megas.png (the DW2 models), megas_draft1.gif (idle, walk, battle idle, move 1,
  finisher in DW1's engine). Magnadramon's walk holds its tail straight up.
- **MetalGarurumon's colours (2026-10-31):** the user first chose "blue A" (steel blue), then sent the classic art
  ("match this"): a light lavender-blue body (measured: hue 240-255, saturation 0.2-0.4, value 0.5-0.8), hot pink
  claws, lemon gold. dw1_new_species.py --recolour LO:HI:HUE[:SAT[:VAL]],... (recolour_clut: palette colours in a
  hue range, not grey, turned; STP bit and transparent black kept; species.json "recolour" through the batch).
  Matched: "240:300:246:0.75:1.4,300:345:332:0.9:1.9,40:65:55:1.2:1.3" (body, claws, gold), size 1.3 (height 516).
  Preview: work/out/previews/megas/metalgarurumon_match.png (the art, DW2's purple, the match).
- **The three in species.json (types 207 MGRU, 208 SERA, 209 MAGN, after DIAX so 181-206 keep their numbers):**
  opponent-only, so not in g4_proposal.json (every proposal entry goes on the evolution chart): "hidden", plus new
  species.json options "level" / "specialties" (g3_patch_sources.py LEVELS edits the copied template row) and
  "techs" / "max_mmd" for DW2 species too (build_species_batch.py passes --techs, --max-mmd, --name, --recolour;
  dw1_new_species.py takes --techs without a proposal entry). Moves are ones whose effects have an anchor row for
  the template's body (the compatibility lists of EFEDAT.EFE; otherwise the game cancels the move): MetalGarurumon
  (Garurumon's) Ice Statue, Giga Freeze, Buster Dive, Megaton Punch, Winter Blast, Ice Needle, War Cry, finisher
  Howling Blaster; Seraphimon (Angemon's) Megalo Spark, Hurricane, Spinning Shot, Confused Storm, Counter, Wind
  Cutter, Dynamite Kick, finisher Hand of Fate; Magnadramon (Megadramon's) DG Dimension, All Range Beam, Delete
  Program, Ice Statue, Pulse Laser, Giga Freeze, Megaton Punch, finisher Genoside Attack. Built (work/out/species):
  101 / 132 / 130 KB, heights 516 / 652 / 512, 8 techs each. Not yet in a disc build.
- **Built (g11_test, 2026-10-31):** work/tools/g12_megacup_patch_sources.py (g3_build.py runs it when MGRU / SERA / MAGN /
  SABR / WARG / DIAB are built): cup 23 answered in C before every cup-record read (tournament.c dw12CupEligible /
  dw12CupFair, DW12_MEGA_CUP_POOL / _INFO; dget.c initTournamentInfo, isTournamentEnabled (trigger 50),
  tournamentCheckEligible, tournamentCheckFair; utils2.c startTournament: the pool unfiltered, won -> trigger 768);
  main.c's PSTAT 3 bound 0x17 -> 0x18; TOURNAMENT_NAMES / TOURNAMENT_GRADES [24] ("Mega Cup", label "U": M is Mech;
  without a 24th GRADES entry opening the schedule crashed, strlen of a stray pointer); schedule rows 9, 19, 29;
  STD_GRADES[23] = Grade S's picture, STD_OPPONENT_BASE_STATS[23] = 380, the 0x3F-0x41 swap skipped for cup 23;
  dw12StdTile for the bracket's icon / palette / projectile-icon / name tables (types 0-111 only): an enemy copy ->
  its partner twin, Machinedramon -> Megadramon, a new Digimon -> its template. New Digimon in the retail cups by
  rule (Grades D-R all, Version 0, element cup by first specialty, body cups by hand; Grade D / C over-levelled
  flags as retail). DGET_REL.BIN (5,368 -> 5,516 B, same 3 sectors) joined g3_build's re-measured overlays. Prizes:
  g9_maps.py "replace" (a retail script swapped, id kept) with work/maps/arena_prizes.dws (#lift-script 214, two
  #subs by shape): win 30000 Bits + DV Chip A or D at random, second place 10000 Bits.
  native_build.py links with --disable-reloc-section: the image had grown to 0x1001000, past the 16 MB window the
  GPU packet links need; .reloc (99 KB) is dead weight at the fixed image base. Now 0xFE8000.
  - Verified (hidden runs, the user's save, trigger 50 set): the schedule (Greymon, screen 223) lists "U" on day 19's
    column, white for WarGreymon; Grade D yellow (over-levelled), the Animal Cup red; Start shows the info text; the
    cup runs (bracket, intro with Grade S's banner) and the partner fights: WarGreymon vs Seraphimon (twice), vs
    Diaboromon; Phoenixmon vs Diaboromon; HerculesKabuterimon vs SaberLeomon; SaberLeomon vs Diaboromon; no crash
    in any run; the prize section with cup 23 / 3 wins: "Winner's Prize: 30000 Bits! DV Chip A!", ADD_MONEY 30000,
    GIVE_ITEM 0x1D. Opponents at the caps (999, HP 9000+); WarGreymon lost every first round on Auto.
  - Not seen in the arena yet: MetalGarurumon, Magnadramon, Machinedramon, MetalEtemon (the draws never put them in
    the partner's first match). Open: the banner (Grade S's), own bracket icons for the new Digimon, Magnadramon's
    walk tail, the difficulty.
  - The user: "SURE". g11_play rebuilt 2026-10-31 21:59 (saves backed up to work/out/backup_g11_play_20261031_2156);
    image 0xFE8000, imports KERNEL32 / msvcrt / SDL3 / USER32; the user's save loads (no crash).
- **2026-10-31: the test menu's Mega line (the user: "add to the f1 board ability to evolve into the megas"):** the
  Evolution page's "Evolve into" already reached every partner type (207-209 too: partner rows exist for every new
  type), among ~95. New row 2 "Evolve into a Mega: < name >" (host/devmenu.c; old age and lose-all-lives moved to rows
  3 / 4, confirm_die with them): game/devmenu_game.c Dev_MegaStep walks MEGA_NAMES by name (WarGreymon, SaberLeomon,
  Diaboromon (the first type: 204, not the boss's 206), MetalGarurumon, Seraphimon, Magnadramon, Phoenixmon,
  H-Kabuterimon / HerculesKabuterimon, MetalEtemon; names a build lacks skipped). Machinedramon left out: an enemy
  type (115), no partner rows. Verified (g11_test, --menu): the row starts on WarGreymon, Right x3 -> MetalGarurumon,
  Enter, close: type 207 in the field. Evolving into 207 / 208 / 209 checked in g11_play (--evolve): models fine, no
  crash. g11_play's exe rebuilt (the disc unchanged), the save loads.
- **2026-10-31: "I still cant join any tourney. Also make the mega tournament every day just now for test purposes":**
  with the user's save (10-29, day 18 17:57, WarGreymon, trigger 50 set) in g11_play the schedule worked as designed:
  today's column all red (retail: same-day entries close at 10 am), tomorrow's Grade B and Mega Cup white, and
  signing up for tomorrow's Mega Cup went through (Greymon: "Do you want to enter? - Mega Cup -"). Probably the user
  tried today's column, or a partner not on any list (MetalGarurumon / Seraphimon / Magnadramon, opponent-only, are
  in no cup). g12 --daily (g3_build.py --mega-cup-daily): the cup on all 30 days (a full day's last cup gives way)
  and today's cells flagged at any hour (fillEnabledTournamentTable). Verified on g11_test: at 17:57 today's column
  has D / C yellow, B / A / U white for WarGreymon, every column has U; a same-day sign-up after 10 am is accepted
  (trigger 37). g11_play rebuild with the flag queued for when the user quits (saves backed up first); the flag is
  temporary (memory: play build flags).
  - g11_play rebuilt with --mega-cup-daily 2026-10-31 23:03 (saves backed up to work/out/backup_g11_play_20261031_2259); the save loads.

### 30.79 Playtest fixes: sleep, the arena camera, the Mega Cup's rounds (2026-11-01) [me]

- **"Sleep animations on new digimon are sometimes weird. Like WarGreymon".** Sleep is slot 0x09 (partner.c
  partnerTickSleep: 0x0B, then 0x09 to frameCount-5, then the fade). Every DW2 species played DW2 anim 100 (the
  knockdown, ends lying) resampled over the template's sleep: it fell flat on the first frame (a pop from standing),
  sat up again midway (the knockdown's bounce; WarGreymon propped himself on an arm, a leg in the air).
  - Renders (work/out/anim_review/sleep_*.png; scratch sleep_cmp.py / sleep_survey.py): the template's own sleep
    retargeted works for some (WarGreymon, SaberLeomon, Flamedramon) but leaves others standing (Veemon, Raidramon,
    MetalGarurumon, Floramon) and flips Gomamon.
  - **New slot source `lie:N`** (dw1_new_species.py lie_down): the species' idle until the template starts lying down
    (its body's mean joint height passing 10 % / 90 % of its drop; 35-70 % of the sleep if it hardly drops: Betamon,
    Megadramon), an eased move (quaternion slerp per bone; Euler easing spun bodies upside down) into DW2 anim N's
    last pose, held. Windows per species in each build JSON (`lie_windows`), e.g. Agumon 2-13 of 25, MetalGreymon
    3-33 of 41, Angemon 38-45 of 51.
  - DW2's knockdown ends on the back (a 150-180 degree body turn) for Gazimon, Crabmon, Tapirmon, Dolphmon, Apemon,
    Magnadramon, MetalGarurumon; no blend from standing looks right (clip 22 ends the same), so these take the
    template's own sleep (slots_by_dw2), MetalGarurumon Gabumon's (17; Garurumon / Monochromon / Elecmon and the
    forced mappings left him standing). standard_moveset.json: 0x09 = "lie:100" plus those overrides.
  - Put in with species_slot_splice.py (slot 0x09 only; every other slot byte-identical) into all 25 DW2 / glTF
    models (backup: work/out/backup_species_20261101); sizes within budgets (PS1-budget ones <= 100,352).
- **"Sometimes in the tournament the camera just looks on the ground"** (with a screenshot). The arena's random
  close-ups (STD_setViewpointRotationFromEntity, camera states 4 / 6) look at `posData[1].posMatrix.workm.t`; so do
  the battle AI's off-screen check, buff rings, the evolution effect, an STD HUD marker, VS. Retail bone 1 is a
  meshless body-centre bone that parents the hips, so GsGetLws fills it while drawing the hips; our tech anchors
  (meshless leaves, dw1_new_species.py) never get a workm. Bone 1 is an anchor on WarGreymon, Magnadramon,
  Candlemon, Crabmon, Dolphmon, Gizamon, Infermon and Kiwimon.
  - Verified (peeks, the user's save, field): old exe bone 1 workm.t = (0, 0, 0), the world origin on the floor,
    with the body at (291, -382, 3090); new exe (267, -327, 3110).
  - Fix (g3_patch_sources.py model_tables): renderDigimon calls GsGetLw on meshless bones of new types (>= 181).
- **"MetalEtemon has 999 everything except 1 skill ... 1 999 for first battle, then 2 999 for second, then 999 in 4
  stats in the final".** STD_initializeOpponent runs before each match with slot = the round; the Mega Cup's base
  (380 x 2.5 +-30 %) put about 40 % of all stats at the cap. g12: tier 23 now rolls all six at Grade S's level
  (750 +-30 %, at most 949; HP / MP x10), then sets 1 / 2 / 4 different random ones to 999 (HP / MP 9999).
  Generated C reviewed; not yet seen in a fight (hidden runs could not get past the 10 o'clock reminder: it fires
  whenever the Tamer walks freely after 10 with trigger 37 set).
- **Test runs:** a PS1 variable's address in the native port is its ps1layout.ld offset + 0x80001000 (PARTNER_ENTITY
  0x171bb4 -> 0x80172BB4; HOUR 0x80152184 on g11_test); --poke writes 32 bits.
- Not changed yet: Seraphimon's and Diaboromon's walks (the user: "weird", "a bit odd"); options as GIFs
  (work/out/anim_review/walk_*_options.gif: rows current / Devimon's walk / Andromon's walk). "Inifinity Burn" is the
  retail US spelling (as "Tremar").
- g11_test rebuilt (imports KERNEL32, msvcrt, SDL3, USER32; SizeOfImage 0xFE9000); g11_play rebuild queued for when
  the user quits.
  - g11_play rebuilt 2026-11-01 16:21 (saves backed up to work/out/backup_g11_play_20261101_1618; still with
    --mega-cup-daily); the user's save loads (WarGreymon), his bone 1 workm.t (267, -328, 3110) beside the hips.

### 30.80 Seraphimon's and Diaboromon's own walks; Seraphimon's Hand of Fate (2026-11-01) [me]
- The user: "Let's rebuild seraphimon and diaboromons walk from scratch like we did war graymon. Figure out the vibe
  they should be walking with then execute. Diaboromon showld be crawly scary and seraphimon could basically just be
  like angemon"; then "seraphimons ult is broken. No damage, no effect?".
- **Walks (work/tools/dw1_mega_walks.py, frames files work/species/{sera,diab,diax}_*.frames.json for slots 0x02 /
  0x03 / 0x04 / 0x23 / 0x24):** bones named by their mesh object (a rebuild may renumber bones). Each loop moves
  him the template's distance at the template's speed (the root track: 0x23 / 0x24 move the fighter in battle);
  planted feet and claws fixed against it (measured: under 2 units a tick while down); footfalls on the template's
  footstep cues (Angemon frames 3 / 11 and 4 / 12 of 17; SkullGreymon 3 / 15, 3 / 16, 5 / 16).
  - Seraphimon: squared to the front (DW2's idle turns his shoulders 21 degrees), upright, 4-12 degrees lean, hips
    22 lower (his legs reach 236 of 248 units standing), Angemon's 17-frame loops (340 / 260 / 600 units); bob,
    sway, torso counter-turn, arm swing, the ten wings fluttering in turn, the front cloth riding over the forward
    thigh; battle walks with the fists up.
  - Diaboromon: his idle is already a crouch on four points (claws on the ground ahead), so a four-limbed crawl:
    lizard order (right hind, right fore, left hind, left fore), claws lifted high tips-up with the elbows over the
    shoulders, reaching past the landing spot and settling, a stalking surge of the body over each footfall, the
    spine snaking toward the reaching arm, the shoulders hunching, the head locked ahead with a twitch of a tilt
    once a loop; run and battle walk a diagonal scuttle (13 frames, 545 units: the template's 1000 per 23 frames);
    the low-HP walk drags the left claw, head low. DIAX (the boss, 1.5x) from his own build (sizes scaled).
  - Shipped: Seraphimon by a full build (below); Diaboromon and DIAX by species_slot_splice.py SLOT=FILE into the
    live models (every other slot unchanged; 182,212 / 185,282 B). species.json "slot_frames" records them. Backup:
    work/out/backup_species_20261101_walks. Previews: work/out/anim_review/walks2/{seraphimon,diaboromon}_old_vs_new.gif.
- **Hand of Fate [V, EFEDAT.EFE tech 0x52 + std_effect.c, reproduced]:** a hidden Mega Cup run with the pool poked
  to Seraphimon only (DW12_MEGA_CUP_POOL 0x8014848C = 0xFED0; the hour poked to 12 on the frame section 0x36 of
  script 268 starts, else the 10 o'clock reminder unregisters first): his finisher (slot 0x35) played twice (charge,
  move) with no attack object, his other moves hit; all eight effects loaded (EFE_LOADED_MOVE_DATA slot 7 = 0x152,
  his effectSlot[3] = 7). The script aims the shot (and draws its ring) by getSourceBoneTransform(1): bone 1's
  world turn. Angemon's bone 1 is his pelvis; Seraphimon's bone 1 was DW2's torso, turned 111 degrees from it
  (efe_source_bones.py), so the shot flew off to his side. Tech anchors (oriented like the template's bone) were
  only made for bones in the effects' anchor lists, not for bones a script reads by number.
  - Fix: dw1_new_species.py --anchor-bones K[@root],... (species.json "anchor_bones"): more anchor bones; "@root"
    hangs the anchor from the body's root at the matched bone's idle place (Seraphimon's nearest bone to Angemon's
    pelvis is a thigh, which would swing the aim with his leg). SERA: "1@root"; 34 bones (the limit), 145,856 B.
    Bone 1 now turned exactly as Angemon's at idle and through the finisher (Angemon's pelvis does not turn in it).
  - Others (efe_source_bones.py): Magnadramon's finisher (bones 9 / 14), Diaboromon's (10 / 14 / 24) and
    WarGreymon's Giga Destroyer (bone 2; it still hits: 2 of 3 in the run) aim off too; Dolphmon's and Kiwimon's use
    anchors already. Not changed (renumbering would void WarGreymon's and Diaboromon's frames files); PLAN.md.
- **Verified on g11_test (rebuilt; imports KERNEL32 / msvcrt / SDL3 / USER32, SizeOfImage 0xFE9000):** the same
  hidden Mega Cup run: Hand of Fate now hits in all three rounds ("attack caster 2 / 3 / 4 victim 1", 60 VBlanks
  after the move starts); shots: the ring at his hips, the golden shot into WarGreymon; his new battle walk seen
  approaching. The user's save evolved to Diaboromon (--evolve 1300:204): he crawls after the Tamer (shots), no
  crash.
  - g11_play rebuilt 2026-11-01 19:04 (saves backed up to work/out/backup_g11_play_20261101_1901; imports KERNEL32 /
    msvcrt / SDL3 / USER32; work/dw1 clean); the user's save loads (partner WarGreymon, type 0xC6), no crash.
- **2026-11-01: Diaboromon's run like the movie (the user, with a still from Our War Game of him scrambling: "I
  really liked the walking animation but the running one I want to be more like this"):** the run (0x04) and the
  battle walk (0x24, the same scuttle) are now a sprawl (Crawl "sprawl", SPRAWL in dw1_mega_walks.py): the body sunk
  90 and tipped 22 degrees nose down about the hips (the spine level), the head held up looking ahead, the claws
  planted 160 ahead of the shoulders and 70 further out (the arms nearly straight at the front of the stride), the
  feet 170 behind the hips and 40 out (the legs trailing nearly straight at push-off), elbows and knees splayed to the
  sides, the hips swinging 9 degrees against the shoulders; diagonal pairs, 15 frames / 636 units (the run's speed),
  claws lower and tipped up less. Planted limbs under 0.2 a tick. Spliced into DIAB and DIAX (180,466 / 183,626 B;
  backup work/out/backup_species_20261101_run); walk, slow walk and the low-HP walk unchanged. Preview:
  work/out/anim_review/walks2/diaboromon_run_old_vs_new.gif.
- **2026-11-01: Seraphimon "sometimes microfreezes" in fights (the user, with an arena screenshot):** his battle idle
  0x21 and stun loop 0x22 were still poses (scratch slotmotion.py: 0.00 body motion; every other species 0.05-0.74).
  Angemon's two slots loop frames 1-17 of 21 (the endloop before the last frame), which dw1_new_species.classify
  calls "complex", and a complex template slot fed from a DW2 clip (0x21 = DW2 idle) or the template (0x22) is held
  as a still pose: he froze whenever he stood between moves. Now his own (dw1_mega_walks.py SERA_STANDS, slot_frames):
  0x21 the battle walk's ready stance, fists up, a light bounce twice a loop, wings breathing (17 frames); 0x22 bent
  forward, swaying and rolling, head hanging, arms limp, wings sagging (25 frames). Spliced (148,628 B).
- **2026-11-01: Magnadramon "never moves her mouth, and she has no sleep animation, she sleeps in the air":**
  - Mouth [V, measured]: her jaw (bone 6 on the head 31) moved only in her DW2 idle (30-55 degrees) and DW2 casts;
    in the 28 Megadramon slots it held 39 degrees (the plain limb mapping leaves it out). Megadramon's jaw is his
    bone 5 (eat 50, scold 64 degrees). dw1_new_species.py "jaw_by_dw2" (standard_moveset.json: 0xeb jaw 6, template
    jaw 5): in template slots the template jaw's turn against its idle, in its head's frame, is carried into the new
    head's frame through both heads' idle orientations; skipped where the chosen mapping moves the jaw already (the
    special-mapped scold and refuse: it opened 115 degrees, twice). Snout-to-jaw gap while eating now 74-103 (was a
    fixed 77), happy 77-100.
  - Sleep: Megadramon's own sleep rises (his body 250 -> 394), so hers did (243 -> 341); DW2's knockdown ends on her
    back. dw1_mega_walks.py magn_sleep: from the idle she sinks until her belly rests on the ground (the body tipped
    30 degrees level), legs tucked, forearms in front, the neck curled down so the head rests on its cheek, the mouth
    shut (1.8x the idle's closing: it never quite closes there), the tail curled round her -x side on the ground,
    wings drooping; 27 frames, held (mean joint height 245 -> 38). One weight drives every turn and IK target, so the
    ease is a blend of the pose, not of Euler angles.
  - Full MAGN build (jaw + slot_frames 0x09; skeleton, TIM, size data unchanged; 131,542 B). Backup of the earlier
    one: work/out/backup_species_20261101_run/MAGN.
- g11_test rebuilt with all of the above (imports KERNEL32 / msvcrt / SDL3 / USER32; work/dw1 clean). Checked on a
  copy of the user's save: the Mega Cup run (pool poked to Seraphimon) starts, he stands in the new ready stance,
  no crash; evolved to Magnadramon (--evolve 1300:209): she floats and follows the Tamer, no crash. Her new sleep
  was not seen in the game (renders only).
- **2026-11-01: "close mouth more often, like when sleeping etc" (the user, on Magnadramon):** the rest for her jaw was
  the idle's first frame, its most open (snout-to-jaw tip gap 77 world units; 46 in her head's frame), and her
  DW2 idle never shuts (35-66). Her shut mouth is in her DW2 casts (jaw turn [114, 0, 0] on the head, gap 21).
  "jaw_by_dw2" gains "shut" (template slots now open from shut by the template jaw's turn; with it the head-aware
  mappings' own jaw turn is replaced, so the scold opens once, 21-81) and "calm" (her idle 0x00 / 0x01 / 0x21 keep
  a quarter of DW2's jaw motion from shut: 22-26); the sleep shuts it fully (dw1_mega_walks.py reads "shut" from the
  moveset). Now shut at rest everywhere (walks, care, conditions, hits 21-25), opening to eat (to 69), when happy
  (35), to scold (81); DW2's own pet, victory and casts unchanged (21-60). Full MAGN build installed (131,482 B;
  backup work/out/backup_species_20261101_mouth); g11_test rebuilt, her save loads, no crash. Close-up:
  work/out/anim_review/walks2/magn_mouth_closeup.png.
- **2026-11-01: "The diaboromons run isnt the crawling one it seems like":** the user was playing g11_play from 19:04
  (disc 19:03:52); the sprawl was spliced into DIAB at 19:10 and the queued rebuild waited for the game to close (two
  g11_play processes were open). Checked on g11_test: following the Tamer while sleepy he plays 0x11, 0x03, then 0x04
  (the animation id peeked at PARTNER_ENTITY + 46: 0x80172BE2), and the shots show the flat sprawl. g11_play rebuilt
  19:52 (saves backed up to work/out/backup_g11_play_20261101_1949; imports KERNEL32 / msvcrt / SDL3 / USER32):
  the disc carries the current DIAB, SERA and MAGN models whole (the sprawl run, Seraphimon's battle stands,
  Magnadramon's sleep; the old still poses gone); the user's save loads (WarGreymon, type 0xC6).
- **2026-11-01: "Magnadramon cant join any tourneys. Otherwise good. Maybe we have the crawling animation for
  diaboromon when he walks then use the running animation for running?"** (asked: the user picked the movie crawl as
  the walk and the fast scuttle back as the run):
  - Diaboromon (DIAB, DIAX): walk 0x02 = the movie's sprawl at walking pace, one limb at a time (lizard order),
    duty 0.56 (at 0.72 / 0.62 the long stride passed the low body's reach: planted claws and feet slid 3-9 a tick;
    now under 0.2); run 0x04 and battle walk 0x24 = the earlier diagonal scuttle (13 frames, 545 units); the slow
    walk 0x03 (tired, sleepy) and the low-HP battle walk 0x23 stay the hunched lizard crawl. Spliced (182,100 /
    185,108 B; backup work/out/backup_species_20261101_walk2). Preview: work/out/anim_review/walks2/diaboromon_crawl_walk.gif.
  - Magnadramon in the cups: the cup rules (g12_megacup_patch_sources.py) only took proposal (chart) Digimon and
    left the hidden ones out, so she was in no cup. HIDDEN_ENTRANTS = {"MAGN": Dino, Wing} (Megadramon's body cups,
    read off script 213 section 0xA entry 3: his are Grades D-R, V4, Mech, Dino, Wing) with species.json's level and
    specialties, and she joins ENTRANTS: Grades D-R, V0, Mech, Dino, Wing, the Mega Cup. Verified on g11_test (the
    user's save evolved to 209, Greymon's talk, section 0x51): the schedule shows D / C yellow (over-levelled),
    B / A white, the Mega Cup white. MetalGarurumon and Seraphimon still in none.
  - g11_test rebuilt (imports KERNEL32 / msvcrt / SDL3 / USER32; work/dw1 clean). g11_play rebuilt 20:12 (saves
    backed up to work/out/backup_g11_play_20261101_2008); the user's save loads (WarGreymon on the plaza, shot).
    PARTNER_ENTITY moved to 0x80172BD4 in this build (ps1layout.ld 0x171bd4): read addresses off the layout.
- **2026-11-01: "he doesnt use the crawling when walking":** partner.c follows the Tamer by distance, not by the
  Tamer's pace (getPartnerTamerCloseness: past 3.5 radii the run 0x04, between 2.5 and 3.5 setPartnerSlowWalking,
  inside it the idle), and setPartnerSlowWalking picks the slow walk 0x03 instead of the walk 0x02 whenever the
  condition has sleepy 0x1, tired 0x2, injured 0x20 or sick 0x40. The user's Diaboromon gets sleepy at 7:00 and had
  10 missed sleep hours (PARTNER_PARA at 0x80155748: condition 0x01; sleepy 7:00, wake 16:00), so all his walking
  was the lizard crawl and the movie crawl never showed. The slow walk 0x03 is now the movie crawl too: 28 frames /
  500 units, duty 0.56, a lower lift and bob, less surge, the head hung 10 degrees (planted claws and feet 0.1-0.2 a
  tick; the 6 / 26 "slides" slip.py reports are the lift-off and landing ticks). The lizard crawl is left only as
  the low-HP battle walk 0x23. Spliced into DIAB / DIAX (181,644 / 184,476 B; backup
  work/out/backup_species_20261101_slow). Preview: work/out/anim_review/walks2/diaboromon_slow_walk_old_vs_new.gif.
  Checked on g11_test with the user's save: sleepy (the zz bubble) he follows in 0x03 as the flat crawl, no crash.
  Triangle opens the menu in the field; R1 held is the Tamer's walk (Tamer anim 2; 3 is his run).
  g11_play rebuilt 21:44 (saves backed up to work/out/backup_g11_play_20261101_2142; imports KERNEL32 / msvcrt /
  SDL3 / USER32; work/dw1 clean).
- **2026-11-02: the user said yes to both open items: MetalGarurumon and Seraphimon in the tournaments, and the
  Megas' finishers aimed by a bone's turn.**
  - Cups (g12_megacup_patch_sources.py): HIDDEN_ENTRANTS gains MGRU (Animal: Garurumon's body cup) and SERA (Wing,
    Human: Angemon's), read off script 213 section 0xA entry 3 (scratch cups.py: template 22 Garurumon D-R, V2, Ice,
    Animal; 20 Angemon D-R, V2, Air, Wing, Human); ENTRANTS gains both. The build prints MetalGarurumon (207): D-R,
    V0, Ice, Animal, Mega; Seraphimon (208): D-R, V0, Air, Wing, Human, Mega. Verified on g11_test with the user's
    save evolved to each (Greymon, section 0x51): D / C yellow (over-levelled), B / A white, as Magnadramon's.
  - Magnadramon's Genoside Attack [V]: its script (EFEDAT.EFE tech 0x4E) reads bones 14 and 9 by number
    (getSourceBoneTransform) and turns each missile by the bone's turn combined with a fixed one; on her DW2 arm
    bones those were 121 / 96 degrees off Megadramon's (his left forearm, right hand). species.json MAGN
    "anchor_bones": [9, 14]: 35 bones with her three anchor-list anchors, past the PS1's 34. So:
    - native_build.py EXACT_FIXES: PARTNER_MOMENTUM_DATA / PARTNER_POSITION_DATA [34] -> [40] (the evolution's
      shard order EVL_D_80067994 and PARTNER_WIREFRAME_SUB already hold 40; evl's order[] 80). Bigger than their PS1
      slots, native_layout.py keeps them out of the PS1 layout (layout_report.txt: native 0x1540 / 0xcd0 > PS1).
      A disc with such a species only works with our exe (the PS1 has room for 34).
    - dw1_new_species.py --max-bones N (build_species_batch.py from species.json "max_bones", MAGN 40; at most
      NATIVE_PARTNER_BONES 40); other species keep the 34 cap.
    - standard_moveset.json jaw_by_dw2 0xeb names her jaw by its mesh object ("jaw_object": 4) instead of its bone
      id: the new pins renumbered her bones (the builder's jaw_bone()).
    - Her model rebuilt whole (132,298 B; backup work/out/backup_species_20261101_anchors). Checked first on a trial
      build: every mesh piece moves exactly as before in slots 0x00-0x04, 0x0b, 0x21, 0x22, 0x24, 0x2e, 0x2f, 0x35
      (scratch cmpmodels.py: 0.0 degrees, 0.0 units); magn_sleep.frames.json remade for the new numbering by
      dw1_mega_walks.py, identical per mesh piece. efe_source_bones.py: bones 9 / 14 now anchors, 0 degrees off.
  - Diaboromon's finisher (SkullGreymon's 0x50) needed nothing: bones 10 / 14 only place two orbs (their turns
    overwritten), bone 24 places the shot, and the shot is aimed by bone 0 (efe_disasm.py). efe_source_bones.py
    now says a flagged bone may be read only for its place.
  - Verified on g11_test (hidden Mega Cup runs, the user's save evolved to the partner, WarGreymon the only
    opponent, DW1_HIT_LOG): with the partner's finisher gauge filled (COMBAT_DATA fighter[0].finisherGoal /
    finisherProgress at 0x8015A974 both poked to 100) and Square pressed (battle_tick.c: Square fires the
    finisher when progress == goal; std_main.c's AI loop starts at fighter 1, so the partner never fires it by
    itself), Magnadramon's Genoside Attack charged (6360), fired (6603) and hit (6711, "attack caster 1 victim 2
    effect 3"); shots: the missiles fly into WarGreymon. Diaboromon's: 7179 / 7422, hit 7515. No crash.
  - Test notes: a registration made by the hooks also needs pstat 4 = the partner's type (tournament.c
    updateTournamentRegistration unsets trigger 37 when the partner differs: the evolved runs lost it within a few
    dozen VBlanks); pstat 2 = DAY. A finisher slot in moves[0..2] is never picked (the partner stood idle).
  - g11_test rebuilt (imports KERNEL32 / msvcrt / SDL3 / USER32; work/dw1 clean). Addresses in this build:
    DW12_MEGA_CUP_POOL 0x801484E0, HOUR 0x801521D8, PARTNER_ENTITY 0x80172C08, COMBAT_DATA 0x8015A95C.
  - g11_play rebuilt 2026-11-02 00:03 (saves backed up to work/out/backup_g11_play_20261102_0001; imports KERNEL32 /
    msvcrt / SDL3 / USER32; the 40-bone partner arrays in, layout_report.txt); the user's save loads (WarGreymon,
    type 198, day 21), no crash.
- **2026-11-03: "diaboromon spins when doing giga freeze, which is weird lol":** his tech_clips put Giga Freeze
  (tech 0x10; DIAB slot 0x36, DIAX slot 0x38: DIAX's list is ordered differently) on fe02 with /spin=1, a whole
  turn of the body during the move. Now "0x10=11" (fe02 without the turn: he rears up and flings his arms, facing
  his target). Built on a scratch copy (same skeleton), only that slot spliced into the live DIAB / DIAX (181,394 /
  184,226 B; backup work/out/backup_species_20261103_gfreeze). Preview:
  work/out/anim_review/walks2/diab_gigafreeze_old_vs_new.gif. Still turning: Buster Dive 0x2F, 0x30, Ice Statue 0x11,
  Winter Blast 0x12, All Range Beam 0x19. Verified on g11_test (his partner moves all Giga Freeze, the Mega Cup vs
  WarGreymon): played four times, hit twice in the round (7206, 7485), no crash. A disc rebuilt without its exe
  crashes at the save load (the exe carries the disc's file table with the model sizes): rebuild both.

### 30.81 The new Digimon's V-pet sprites: the battle's pixelated status and the bracket icons (2026-11-04) [me]

- **The user, 2026-11-03:** "Now we just need to fix the icons of the new digimons, then how they look when
  pixelated in battle, then it will look good." Asked (sprite art): "Auto-generate from models"; (17 models'
  textures in the way): "Yes, rebuild them" (in the end no model had to be rebuilt, below).
- **What the game uses [V]:** both are the Digimon's original V-pet (Digital Monster toy) sprite, 16 x 16, four
  frames: idle, idle 2 (alternating every 10 ticks), attack (battle_main.c flatSprite 2), hit (3).
  - The flat ("pixelated") status: model.c renderFlatDigimon draws a vertical card of 15 x 15 texels of the
    Digimon's own texture, u 0xE0 / 0xF0, v pixelOffsetY + 0x60 / 0x70, CLUT row 15. Every retail TIM holds the
    four frames there, black and white (row 15: 0 white 0x7FFF, 1 near-black 0x0421, 2 transparent). The new
    species had texture or nothing there (WarGreymon's grey box, Magnadramon's corner empty).
  - The tournament bracket: std_main.c STD_renderBracketDigimon draws a type's 32 x 32 block (the same four
    frames, in colour) of STDTIM.BIN's first two pictures (VRAM x 896 / 960, 64 blocks a page; types 1-111, blocks
    47-51 of page 2 the projectile icons, 52-63 empty), palette STD_DIGIMON_SPRITE_CLUT[type] (rows 0-6 of
    (288 / 304, 480); rows 7-15 empty). G12's dw12StdTile gave a new Digimon its template's block (Seraphimon showed
    Angemon).
- **work/tools/vpet_sprites.py** (new): `make` renders each built species in four poses (battle idle 0x21 first and
  mid tick, its first tech's furthest-reaching tick, the stun 0x22's) side on facing left (long bodies) or three-
  quarter (upright ones), one frame for all four (a pose leaving it gets its own), and reduces them to 15 x 15:
  black-and-white (outline black, the darkest quarter of the inside black, specks and strays removed) and colour
  (most common colour per cell, brightened, one 15-colour palette for the four, dark outline round it). `apply`
  writes the black-and-white frames into the species' TIM where no primitive samples (each textured triangle
  rasterized in texture space, texels within 0.75 of it counted as used): the retail corner when free (15 species),
  else up to four free 15 x 15 spots (u <= 240, v <= 112: the frame's quad runs to u + 15), and records them
  ("flat_uv"). Fewer than four spots: Flamedramon 2 (idle and hit share), Infermon 1 (one still frame).
  Output in work/out/vpet (game-derived; preview.png). build_species_batch.py re-applies it after a rebuild into
  work/out/species. Checked: every species renders pixel-identical with the new TIM (two views each); palette row 15
  used by no species' primitives (row 14 at most).
- **work/tools/g13_vpet_patch_sources.py** (new; g3_build after G12): model.c DW12_FLAT_UV (per new type, the four
  frames' (u, v), 0xFF none) used by renderFlatDigimon; DW12_VPET_BRACKET / _CLUT (32 x 32 4-bit blocks and
  palettes, 16 KB) and dw12StdIcon / dw12StdIconsReset in main (the arena overlay STD_REL.BIN had no room: 432 B
  over its retail 91 sectors with them there); std_main.c draws dw12StdIcon(type, dw12StdTile(type)): a new type's
  block uploaded (LoadImage) into page 2's empty blocks 52-59 (tiles 117-124) with its palette in rows 8-15, the
  first time it is drawn after std_setup.c loads STDTIM.BIN (reset there); a ninth keeps its template's. mwcc
  wants a prototype before each new function.
- **Verified on g11_test** (imports KERNEL32 / msvcrt / SDL3 / USER32; work/dw1 clean): the Mega Cup bracket with
  the pool poked to Diaboromon, MetalGarurumon, Seraphimon, Magnadramon, SaberLeomon and the user's WarGreymon:
  all eight icons the new sprites in their colours. The partner's flat sprite forced (PARTNER_ENTITY + 52 poked to
  isOnMap 1, isOnScreen 1, flatSprite 0 / 2 / 3): shown as the black-and-white card in the arena intro; a VRAM dump
  in the field has WarGreymon's four frames at its table's spots (0 of 900 texels differ) and row 15 right. In the
  field the card is edge-on to the camera (it faces the entity's side, as retail's). No crash.
  - Test notes: --poke values are signed (0xD1D0CFCC clamps to 0x7FFFFFFF: pass it negative); texture page 0x15
    is VRAM y 256 (the partner's texture at y 384). Addresses in this build: DW12_MEGA_CUP_POOL 0x8014C758, HOUR
    0x80156450, COMBAT_DATA 0x8015EBD4, PARTNER_ENTITY 0x80176E80.
- Backups: the species TIMs before, work/out/backup_species_20261104_vpet.
- g11_play rebuilt 2026-11-04 (saves backed up to work/out/backup_g11_play_20261104_0127; imports KERNEL32 / msvcrt /
  SDL3 / USER32; work/dw1 clean); the user's save loads (WarGreymon, type 198, day 21), no crash.

### 30.82 Icons everywhere: Battle Mode and Veedramon; Terra Force aimed; the stun chances lowered (2026-11-04) [me]
The user: "icons everywhere"; "seems like terra force doesnt go towards the enemy but above them"; "I have gotten
double paralyzed 3-4 times, and triple once ... Green Trap 30%, Ice statue, 25%, thunder justice 20%, megalospark 20%".
- **Where the game draws Digimon icons [verified, decomp]:** the arena bracket (G13), the flat status (G13), the
  evolution chart (G5 / §25: every partner already has its own; 86 boxes checked in a labelled render,
  work/out/previews/chart_labelled_20261104.png), Battle Mode's select screen and its VS MODE / round screen
  (vs_select.c, vs_scene.c: through G1's TEMPLATE_TYPE, so the template's). The status screen shows the 3D model;
  save / registration lists and the battle HUD are text only.
- **Battle Mode sprites (G13):** vs_select.c / vs_scene.c draw the top two 16 x 16 frames of a type's 32 x 32 block of
  16TAISEN.TIM (VRAM 896, 0; 8 blocks a row from type 3; CLUT (288, 480 + DIGIMON_SPRITE_CLUT[type]), rows 0-4);
  the bottom halves are never drawn there. dw12VsIconsLoad (main, model.c) puts each new type's two idle frames
  (the top half of its bracket block) into the bottom half of block type - 180 and its palette at
  (288 + k / 16 * 16, 496 + k % 16); dw12VsIconSlot gives the draw code the slot. Called after both loads of the
  sheet: VS__loadTextures and VS_loadVSAssets, which loads STDTIM.BIN (pages 896 / 960, CLUTs (288 / 304, 480-495))
  over it and then 16TAISEN again [verified: VRAM dumps on the select screen, the VS MODE screen and in a fight;
  the first build used rows 488-503, which STDTIM's empty CLUT rows zeroed: player 1's icon vanished on VS MODE].
- **Veedramon (G1, type 180):** `vpet_sprites.py veed <dw1> <g1 mods> work/out/vpet_veed work/out/vpet` builds a
  species folder from G1's files (VEED.MMD, ALLTIM slot 180, Greymon's skeleton), makes its sprites and writes the
  flat ones into that folder's VEED.TIM (four free spots: (176, 0), (240, 48), (96, 96), (112, 96)); g3_build.py
  takes it for slot 180. G13 now starts at 180 (30 types). `make` redraws preview.png from every JSON in the folder.
- **Test card:** scratchpad vsicons/vs_card.py registers types in a copy of a card's saves (registration at payload
  + 0x500, checksum at + 0x4FC = byte sum of 0x4E4 + 0xA00); vs.sh runs Battle Mode with card1 / card2 (player 2's
  menus with --press2).
- **Verified on g11_test:** select screen: WarGreymon, Flamedramon, Veedramon (player 1), Diaboromon, Gomamon,
  Triceramon (player 2) in their own sprites, idle frames alternating, Agumon and Greymon retail; VS MODE screen:
  WarGreymon and Diaboromon; the fight (WarGreymon vs Diaboromon) ran. No crash.
- **Terra Force:** BTL_steerTransformTowardPoint turns a projectile about y only (in.vy = 0; pitch kept), so the ball
  thrown from 850 over his head flew level over the target [verified, battle_effect.c]. dw2_fx_efe.py tech option
  `"aim_middle": true` (Terra Force only; the six other blocks byte-identical): each tick after the throw the ball's
  y moves by (target middle - y) * speed / horizontal distance (BTL_getTargetDigimonSize, BTL_getVectorLength;
  straight to the middle within one tick's flight). efe_sim.py gained BTL_getVectorLength. Simulated: hit at y -396
  on a 400-tall target (before: -1100). In game (tower floor 1, the user's save, --moves 0x34): thrown, hit, burst
  on the target, 1289; that fight's target stood close, so the long-range arc was seen only in the simulator.
- **Stun [verified, battle_main.c BTL_applyMoveStatus]:** rolled on a hit (after the hit chance), statusChance %;
  200-240 ticks (20 a second: 10-12 s); no roll while stunned (no stacking, nothing queued); hits do not end it;
  Protection blocks statuses for the battle, Various / Omnipotent cure. **Lowered** (new_techs.json
  "retail_changes", applied in MOVE_DATA by g6_patch_sources.py): Green Trap 55 -> 30, Ice Statue 38 -> 25,
  Thunder Justice 32 -> 20, Megalo Spark 23 -> 20 (checked in the generated diff: only that byte changed).

### 30.83 The arena camera for big fighters; Terra Force armoured after its first quarter (2026-11-04) [me]
The user: "the arena is a little bit too zoomed in when there are big megas fighting"; "terra force needs to be
cancelled if interrupted within 1/4th of the animation. So if 26% of the animation has been played, it's not
interrupted".
- **Camera [verified, std_main.c / vs_camera.c]:** a fight cuts between the orbit camera (state 1:
  STD_/VS_setCameraOrbit: at least STD_DEFAULT_CAM_MIN_DISTANCE 1000 from the midpoint, else separation x 2.5, 1000
  up, aimed 700 below itself), the attack close-up (state 3: a STD_CAMERA_PRESETS entry, 1200-3000 from the
  attacker) and the hit close-ups (state 4: STD_RANDOM_VIEWPOINTS, 512 aside and up, 1200 off). All fixed: framed for
  fighters up to 500 tall (Megadramon, the tallest retail cup entrant); the Megas are 516-652, Diaboromon's final
  form 860. Battle Mode's copies are the same.
- **work/tools/g14_battle_patch_sources.py** (new; g3_build after G11 balance): btl.c (main) dw12ArenaCamOrbit
  (the orbit code with the minimum distance, the height and the aim times the taller fighter's height / 500;
  STD_setCameraOrbit / VS_setCameraOrbit now call it: STD_REL.BIN had 72 bytes left, now 0x2d63c of 91 sectors)
  and dw12ArenaCamScale (the close-ups' offsets times the same factor, after STD_/VS_selectRandomCamera's preset and
  in STD_/VS_setRandomViewpoint). Fighters up to 500 tall: unchanged.
- **Terra Force:** a hit cancels any tech (BTL_tickAttackHits, STD_tickAttackHits, VS_resolveAttack: the effect
  removed, ATTACKING cleared, a hit reaction). new_techs.json "interrupt_until_percent": 25 -> dw12TechArmored
  (main): attacking with that tech and animFrame * 100 > frameCount * 25 (animFrame runs 1..frameCount, anim.c):
  the hit lands (damage, number, particle flash, iframes) but no cancel, reaction, knock-back, turn (BTL_retargetAfterHit)
  or status. Damage still drains (damageTick, from hpDamageBuffer). Hit chance on a defender in a tech animation is
  100 % (BTL_calculateHitChance), so the miss / block path never sees it.
- **Verified on g11_test** (imports KERNEL32 / msvcrt / SDL3 / USER32; work/dw1 clean; the warnings in the patched
  files are retail functions'): Battle Mode WarGreymon vs Diaboromon: camera states read (8 intro, 1 orbit, 3, 4),
  the orbit and attack close-up frames further out than the old build's at the same VBlanks, the flattened
  Diaboromon's V-pet card no longer filling the screen; no crash. Tower floor 1 (the user's save, --moves 0x34,
  DW1_HIT_LOG): an enemy hit WarGreymon 105 VBlanks into a Terra Force and the ball still hit 6 VBlanks later (a hit
  would have removed the effect before). Not seen: a hit in the first quarter (cancel as before), the Mega Cup
  arena itself (the same function as Battle Mode's).
- Test notes: --peek takes at most 16 per run; VS_CAMERA_STATE / VS_DEFAULT_CAM_MIN_DISTANCE in this build at
  0x80157034 / 0x80157060.

### 30.84 WarGreymon's finisher: MetalGreymon's volley from his chest, his own launch animation (2026-11-04) [me + agent]
The user: "Have a look at wargraymons ult. It's not working. Can we do something about this? Does he have a finisher
in dw2 we can steal?"; after the options: "3 is good" (keep Giga Destroyer, fix where it fires from, own animation).
- **Findings (an agent, read-only; runs on g11_play) [V]:** his finisher is tech 0x4F Giga Destroyer (index 8 of
  his list, MetalGreymon's; slot 0x36, DW2's generic cast clip 80 retargeted). It fired and hit 6 of 6 uninterrupted
  (1045-1223 damage; one charge cancelled by a hit, the retail rule). EFEDAT 0x4F places two launchers from
  getSourceBoneTransform(2) plus offsets (75, -20, +-95) / (102, -132, +-60), MetalGreymon's chest; on WarGreymon
  bone 2 is his pelvis, 138 degrees off: the launchers sat on one side at his head and shoulder. DW2 gives WarGreymon
  only Terra Force (skill 56, already tech 112). Options measured (dw2_fx_efe.build_block in memory): Fire Tornado
  (99) as a Great Tornado 0x4e1c fits; Terra Force with its aura 0x700c does not; one free finisher id (110) left.
- **Missile heading [V, efe_disasm + the vecmath code]:** each launcher's turn = euler2(bone) * (0, -1024, 2048) *
  (1024, 0, 0), then x = z = 0 and y + 2248 / 1848; missiles fly along their +z at 128 a tick and home on the target
  from tick 6 (200 a tick, 800 at ticks 20-24). With MetalGreymon's idle bone-2 turn: headings +-1848 = about 18
  degrees either side of straight ahead (scratch gigad/heading.py).
- **Fix (g14_battle_patch_sources.py, species.json WARG "bone_fixes"):** BTL_ / STD_ / VS_getSourceBoneTransform
  call dw12SourceBoneMatrix (main, btl.c): for a listed type and bone it returns bone `on`'s world matrix composed
  (CompMatrix) with a fixed one, computed at build time from the two models (the retail tables read from the
  decomp's git HEAD: by G14 the build has grown model.c's): turned as MetalGreymon's bone 2 is at idle, placed at
  (0, -440, -20) in his battle stance. WARG: bone 2 on his chest 5 -> rotation [8, -9, -4096, -3093, -2685, 0,
  -2685, 3093, -13] / 4096, translation (-5, -58, -11). Checked offline: composed onto his battle-stance chest it is
  MetalGreymon's idle matrix at (0, -440, -20); the launchers at (+-95, 472 up, 90 ahead) and (+-60, 404 up, 183
  ahead), in front of his chest (its front is 71-80 ahead there). Every other type: calculateBoneMatrix as before.
  Overlay sizes unchanged (the call replaced in place).
- **Animation:** dw1_warg_anims.py TECH_GESTURES "giga_destroyer" (slot 0x36, 51 frames on MetalGreymon's timing):
  braced crouch, both arms swung out wide and back (the chest bared), a lean back, a jolt back at each salvo (30 /
  35 / 40), back to the stance by 48. Spliced into the live WARG.MMD (species_slot_splice.py 0x36=FILE; 125,368 B;
  backup work/out/backup_species_20261104_gigad); species.json slot_frames 0x36 for full rebuilds. Previews:
  work/out/previews/warg/giga_destroyer_poses.png, giga_destroyer_ingame.png.
- **Verified on g11_test** (imports KERNEL32 / msvcrt / SDL3 / USER32; work/dw1 clean; tower floor 1, the user's
  save; COMBAT_DATA fighter[0] finisherGoal / finisherProgress at 0x8015F674 poked to 100 / 100 with 6553700, Square
  5 VBlanks later; DW1_HIT_LOG): charge (slot 0x36 started), the move 243 VBlanks later, hit 153 / 150 VBlanks after
  that in both uninterrupted tries (one charge cancelled by an enemy's hit). Shots: smoke and missiles leave the
  front of his chest towards the opponent, arms out wide; the burst on the opponent (1012). The opponent stood far:
  the missiles swing past and home back (retail homing; MetalGreymon's control in the agent's run hit after 99-102
  at a closer range).

### 30.85 WarGreymon's finisher is Terra Force; the regular Terra Force's ball half the size (2026-11-04) [me]
The user, after §30.84: "Maybe terra force should be his finisher then."; asked what then goes in Terra Force's
regular slot: "Let's make Terra Force the normal attack, and make the ball 50% smaller. Then make the ulti normal
size."
- **Why it needed more than a list change [V, battle_main.c]:** a finisher is any tech id in 0x3a-0x70
  (BTL_startQueuedMove: NO_AI_FLAG, the charge-up aura for 0x50 ticks, then the animation; BTL_calculateDamage:
  (offense + power) x specialty factor / 30, defense ignored, times finisherChargeup / 40 for the partner, 100-200 %
  for an enemy). Terra Force's id 112 is in that range and G6 keeps it out of it (35 tests, §30.77). Two techs: the
  regular one stays 112; the finisher takes 110 (Glacial Blast, an all-zero row, the last free retail id).
- **new_techs.json:** 112's ball (cast1) size 1.6 -> 0.8, the burst kept at 1.8 (size scales only the look; the hit
  test is BTL_checkCollisionWithDefaultPower's own radius). New 110 "Terra Force", `"finisher": true`: 112's effect
  as it was (ball 1.6, burst 1.8, the anchor 850 up, aim_middle, interrupt_until_percent 25), stats from Giga
  Destroyer's finisher row (power 215, MP 40, accuracy 100, iframes 1, range 2) with Terra Force's distance (490000)
  and specialty (Fire). Retail finisher rows' unk3 (a "needs a target" bit) varies 0-3 among both kinds: left 0 as
  every dw12 tech.
- **g6_patch_sources.py "finisher":** only a taken-over id in 0x3a-0x70; it stays in the finisher range (not_finisher
  leaves out only the regular taken-over ids), is not learned on evolving or loading (is_dw12 lists the regular ones:
  else evolution would also have equipped it in slot 1) and is not on tech chart page 2.
- **His list (g4_proposal.json, WARG.json techs):** index 8 0x4f -> 0x6e; the finisher slot stays 0x36 (the user's
  save keeps it as moves[3]). Slot 0x36 plays 0x34's animation: species_slot_splice.py SLOT=SRC (one blob; WARG.MMD
  125,368 -> 122,286 B; every other slot byte-identical; backup work/out/backup_species_20261104_terrafin);
  species.json "slot_same" {"0x36": "0x34"} (dw1_new_species.py --slot-same, build_species_batch.py) for full
  rebuilds. His bone fix and the Giga Destroyer animation are dropped (efe_source_bones.py: no other tech of his reads
  a bone by number); g14's bone-fix table is now empty (its { -1 } placeholder), the mechanism kept.
- **Finisher + armour [V, battle_main.c]:** the charge has no ATTACKING flag, so a hit cancels it as any finisher's;
  in the animation after its first 25 % a hit lands but the move goes on. The finisher block of the hit code still
  runs then (aura and charge-up timer removed, NO_AI_FLAG cleared: the others act again a little early);
  BTL_removeFinisherChargeup only removes the timer object, not finisherChargeup, so the damage bonus stays.
- **Verified on g11_test** (build: G6 "ids 112 left out ... 35 tests", tech chart page 2 still 7 techs, G14 armour
  for both, bone fixes none; imports KERNEL32 / msvcrt / SDL3 / USER32; work/dw1 clean). Tower floor 1, the user's
  save, `--moves 1250:0x34,0x34,0x34`, the gauge poked at 0x8015F6B4 (COMBAT_DATA moved to 0x8015F69C; finisherGoal
  at +0x18), DW1_HIT_LOG / DW1_DMG_LOG; runs repeat VBlank for VBlank:
  - regular Terra Force: slot 0x34 at 1899, hit at 1992 (1172 -> 1289 after G11) and 2172 -> 2304 (1241), on the
    Garurumon copy (type 144, Ice / Air / Battle: Fire x 40/30). The small ball over his raised gauntlets.
  - finisher: charge 0x36 at 2499, the move 0x36 at 2742 (243 VBlanks, as Giga Destroyer's), hit 2853 with its own
    effect block, move 0x6E: 1569 -> 1725 (finisher formula: (999 + 215) x 40/30; Giga Destroyer did 1012 there,
    Mech x 25/30). The ball twice the regular one's size. A first try was cancelled in its charge by an attack
    already in flight (type 144's, launched 2811, hit 2922): he then used the regular Terra Force (the retail rule).
  - Previews: work/out/previews/warg/terra_force_normal_vs_finisher.png (close-ups), terra_force_finisher_ingame.png.

### 30.86 The armour froze a fighter; Terra Force over MetalEtemon; misses against fast opponents (2026-11-04) [me]
The user (Mega Cup, WarGreymon vs MetalEtemon, screenshot: "FINISH!! PUSH", "Terra Force"): "small terraforce just
flew over metaletemon. Also now wargreymon appears frozen. Cant attack and cant be attacked."
- **Cause of the freeze [V, std_main.c / battle_main.c / vs_combat.c]:** G14's armoured branch (§30.83) kept the
  fighter ATTACKING but set invulnerableTimer = the hit's iframes, and the hit had set his isHit. Retail counts
  invulnerableTimer down only in the hit state (STD_tickHitState, BTL 999, VS 1583), ends an attack only at 0
  (STD_tickFighterAction: `if (invulnerableTimer <= 0)` clears ATTACKING) and clears isHit only for a fighter that
  is not attacking; isHit set = findAABBHitEntity's hits skip him. So after any hit in the armoured 75 % of Terra
  Force he stayed in the attack state forever (its end code adding finisher progress every tick: the FINISH!! PUSH
  prompt) and could not be hit. In all three modes; it was already in tf2 (§30.85: no WarGreymon animation after the
  hit at 3066) and went unnoticed. Retail never has an attacking fighter with invulnerableTimer > 0 (the block path
  needs a failed hit roll; a defender in a tech animation is hit 100 %: STD_applyPartnerStatsToFighter too).
- **Fix (g14_battle_patch_sources.py):** dw12ArmorTick(id) (main, btl.c), called first in BTL_ / STD_tickAttackState
  and VS__tickDigimonAttacking: for an attacking fighter with invulnerableTimer > 0, count it down (to 0 once his
  animation is over: frameCount reached and not playing), then clear isHit. The armoured hit's immunity is the
  hit's iframes + 20 ticks (ARMOR_TICKS; a retail victim is immune through its 41-frame knock-back, then iframes).
  - Verified on g11_test (the tf2 run again, COMBAT_DATA now 0x8015F76C, gauge at 0x8015F784): the enemy's hit at
    3066 lands 72 VBlanks into Terra Force (56 damage), the move goes on and hits at 3102 (897); the enemy's next
    attack (3117) is taken normally; he then charges and fires the finisher (3243 / 3486, hit 3594: 1414) and
    starts another Terra Force at 3735. Compile warnings only in retail code.
- **The ball over MetalEtemon [not reproduced]:** findAABBHitEntity is a 3D box test (the target's box centred
  height/2 up, radius/2 wide; the ball's box (100, 700, 100)): MetalEtemon (radius 130, height 265) is inside the
  ball's height reach from anywhere below about 965 up. efe_sim.py now tests that way (--side / --radius /
  --height): T112 hits him at 150-700 ahead and 0-300 to the side (ticks 25-42). Left as is; likeliest: he was in
  a hit reaction (isHit set: every DW1 attack passes through then), or it belonged to the freeze (he was hit in
  that throw).
- **"I miss 4 times in a row ... especially with infinity burn" [V, retail formula, unchanged by us]:** hit chance
  = accuracy - (accuracy/2) x (defender speed - attacker speed/10) / 999, that term x 1.2 against a defender in its
  battle stance (0x21 / 0x22); 100 % on a stunned / flattened defender or one in a tech animation. Mega Cup
  opponents roll speed 525-949 or 999 (g12). Infinity Burn (accuracy 79) against a standing opponent: 61 / 49 / 42 /
  37 % at speed 500 / 750 / 900 / 999; at 999, 3 misses in a row 25 %, 4 in a row 16 %. Pulse Laser (72): 34 % at
  999. Options offered (not changed).

### 30.87 Terra Force's ball drawn on its hit point; ball-sized hit box (2026-11-05) [me]
The user: "it seems like if the opponent is moving while terra force is used, it will spill fly out to the crowd
while the attack still does damage. We need the ball to track to the enemy".
- **Cause [V, dw2_fx_efe.py tracks + efe_sim.py]:** the ball the player sees is DW2's model (cast1, bone 0) drawn at
  the carrier's transform + its baked offset rotated by the carrier's facing. DW2's own animation throws the ball:
  bone 0 moves forward from 14 ticks after the throw, 1384 units by the end of its animation (times size: 2768 for
  the finisher). The unseen carrier flies at 30 per tick and steers to the target (BTL_steerTransformTowardPoint,
  0x80 per tick about y; aim_middle for the height) and its box is what hits. So the drawn ball ran ahead of the hit
  point; when the carrier turned after a moving target, the ball swung out sideways. Its animation ends 26 ticks
  after the throw, so it vanished while the carrier flew on (up to 50 ticks) and hit unseen. efe_sim.py
  --move-x 15 (target 1000 ahead, walking sideways): the drawn ball passed 355 from him at tick 45, flew on to
  (1473, -1624), vanished at 52; the carrier hit at 60. Against a still target the ball was 511 past him when the
  hit came. This is also the likeliest cause of §30.86's "small terraforce just flew over metaletemon".
- **Fix (new_techs.json 112 and 110, cast1):** strip_travel 0 (the carrier moves the ball, as Demi Dart's and
  Marching Fishes' already do) and a new part option hold_last (dw2_fx_efe.py trk_tick_hold): a projectile's tracks
  that run to the end of its animation keep their last frame until it hits or times out. The other six tech blocks
  are byte for byte the same (only emitted when a part uses it).
- **Hit box:** with the ball on its carrier it covered the target for ~28 VBlanks before the hit (in game, tower):
  the drawn ball is 339 from its middle (size 0.8; 680 for the finisher) and the default box 100. hit_box
  (250, 700, 250) for 112, (500, 700, 500) for 110: the ball grows from about half size at the throw to full 13
  ticks later; 300 hit an enemy next to him the moment it was thrown. Hits come sooner (efe_sim, target 1000 ahead:
  still 47 -> 42, walking sideways 60 -> 46; 1500 ahead 64 -> 59; the finisher 34 / 35 / 51) and the finisher's box
  also catches a target walking away at 15 per tick (tick 68).
- efe_sim.py: --move-x / --move-z (target moves per tick) and --path K (each drawn object's position and its
  distance to the target's middle every K ticks).
- Verified on g11_test (tower floor 1, Terra Force x3, the user's card): hits and damage logged for every throw
  (1289, 1113, 1254; finisher 1335); shots: the ball stays over his head while an enemy's attack lands (89), then
  flies to the enemy and bursts on reaching him; the finisher the same. Not reproduced in the Mega Cup arena (no
  test recipe for it); the sideways case rests on efe_sim (with the default box the drawn ball curves with the
  carrier and is on it at the hit, tick 60 as before). A target walking away at 15 per tick or sideways at 30 still escapes the
  normal ball (it times out after 50 ticks), as before; the ball now stays visible until then.

### 30.88 Terra Force: no armour; an early hit cancels the ball too, a later one leaves it flying (2026-11-05) [me]
The user: "Wargraymon takes damage but doesnt flinch like normal digimon. but only when using terra force ... Other
moves also interrupts when attacked, but the character falls down", then (asked how it should work): "in the
original, the ball is an entity that isnt cancelled at some point in the fighting animation, no? Take thunder justice
for example. It can't be interrupted at some point. That's what I wanted for terra force, because prevously ... it
never got interrupted".
- **Retail [V, battle_main.c / std_main.c / vs_main.c, battle_effect.c]:** a hit always ends the attack and knocks
  the fighter back; {BTL,STD,VS}_removeMoveEffect stops only the sub-effect BTL_startEFE returned (the main script,
  BTL_stopEFESubEffect: inst NULL, frame -1). What that script already spawned keeps running, so a launched
  projectile flies on and still deals the tech's damage (BTL_getAttackTech: the tech from the attack's effect slot and
  the caster's move list, not his state). Terra Force's ball is spawned at tick 3 (held over his head until the
  throw), so before §30.83 a hit never stopped it. The animation is 41 ticks (20 a second: VSync(3)); 25 % = tick 10.
- **Change (g14_battle_patch_sources.py):** the armour (§30.83: no reaction past 25 %) and its dw12ArmorTick
  (§30.86's freeze fix, needed only for the armour) are gone. dw12CancelEarlyTech (main, btl.c), just before
  removeMoveEffect in all three modes: a tech with interrupt_until_percent hit while animFrame x 100 <= frameCount x
  25 has every sub-effect of its slot stopped (the ball too). Later hits: retail (he reacts; the ball goes on).
- dw2_fx_efe.py: a held projectile thrown with the controller gone (inst_ctrl's frame < 0) plays the throw sound
  itself (the controller's would be lost); only Terra Force (112, 110) has a held projectile, the other six blocks
  are byte for byte the same. efe_sim.py --stop-main N (the main script stopped at tick N): T112 hits at tick 42
  whether it is stopped at 8, 15, 40 or never; the throw sound at 25 when stopped.
- Verified on g11_test (tower floor 1, the user's card; COMBAT_DATA now 0x8015F71C, gauge 0x8015F734): an enemy hit
  27 ticks into Terra Force (2292) put him in his hit reaction; the ball, over his head, went on and burst on that
  enemy (2325, 1090). A hit 8 ticks in (2496): the gathering sparks vanish, he is knocked down, no Terra Force hit.
  Finishers (0x6E) hit for 1850 / 1214 / 1375; two charges were broken by hits during the aura (retail). No crash
  in four runs; compile warnings only in retail code.
- Seen: an enemy standing right under the ball (it had just hit him in melee) gets it spiralling down onto him
  (BTL_steerTransformTowardPoint's 0x80 a tick turn at 30 a tick: ~13 ticks), as before.

### 30.89 Terra Force: cancelled by any hit before the throw; the normal one's burst halved (2026-11-05) [me]
The user: "make it so it can be interrupted if the ball hasnt been fired yet. Seems like it still cant be cancelled"
(§30.88 cancelled it only in the first 25 % = 10 of 41 ticks; the ball over his head for ticks 3-25 then went on),
then "normal terra force should be smaller than the ult".
- **Change (dw2_fx_efe.py):** a held projectile (one spawned before the fire frame: only Terra Force's) dies, and its
  tracks with it, when the controller's instance frame (inst_ctrl) is below 0 while it is still held; once thrown
  (its tick >= the hold, 25) it flies on. A hit stops exactly the controller (retail removeMoveEffect: the sub-effect
  BTL_startEFE returned, the first spawned, the controller), so the rule is tied to the throw itself, not a share of
  the animation. g14's dw12CancelEarlyTech and new_techs.json interrupt_until_percent are gone (G14 no longer edits
  battle_main.c / vs_main.c; std_main.c only for the camera). The throw sound from a ball whose controller is gone
  (§30.88) went too: it no longer happens before the throw. The other six blocks are byte for byte the same.
- efe_sim.py --stop-main: stopped at 2 / 8 / 15 / 24, nothing more is drawn after it and no hit; at 25 / 26 / 40 or
  never, the hit at tick 42.
- Verified on g11_test (tower floor 1; COMBAT_DATA now 0x8015F5AC, gauge 0x8015F5C4): a hit 8 ticks in (2496): the
  gathering sparks fade (2502) and are gone (2508), he is knocked down, no Terra Force hit. With the engine-side
  cancel removed this is the EFE rule at work, so the controller is what a hit stops in our build. A hit 27 ticks in
  (2292, after the throw at 25): the ball hit (2325, 1090). Finishers 1850 / 1214 / 1375; no crash.
- **Size:** the balls were 0.8 / 1.6 (§30.85) and look so in game (the gathering sparks at the same tick, 2265 vs
  2943, about half), but the burst on the target was 1.8 in both: Terra Force (112)'s burst 1.8 -> 0.9. In game
  (1984): a small burst on the enemy.

### 30.90 MetalGarurumon's hit reactions: a recoil of his own (2026-11-05) [me]
The user (arena screenshot, WarGreymon's Terra Force on him, 1008): "metalgarurumon model breaks when attacked".
- **Cause [V, renders, species_pose_preview.py]:** a hit plays 0x28 (from the front) or 0x29 (from behind)
  (STD_handleHitReaction -> STD_startHitAnimation; the same in BTL / VS). Both were his template's (Garurumon, 22)
  retargeted with the plain limb mapping (§G4 round 2): Garurumon rears onto his hind legs (0x28) and bucks, rump up
  (0x29); on MetalGarurumon a hind leg flew out sideways (0x28 t12) and both hind legs swung over his back (0x29 t4).
  Tried (scratch builds, work/out untouched): mappings structural (= plain here), special (tipped onto his head),
  rigid (= plain); donors Monochromon 47, Unimon 33, Elecmon 18 (the legs folded into impossible shapes in all);
  his own DW2 clips 20 / 21 (tumbled onto his back: DW2's hop is the game's, §G4).
- **Fix:** work/tools/dw1_mgru_hits.py (numpy, -P -E): frames files work/species/mgru_hit_front / mgru_hit_back
  .frames.json (41 / 61 ticks, the template slots' lengths, no root track: the builder keeps the template's
  knock-back root records, 460 back / 700 forward), from his battle stance (0x21's first frame): the whole body
  (the root's children 1, 2, 16, 19, 22) tipped about the ground under the hind feet by up to -20 degrees (front
  hit: rears back), or under the front feet by up to +14 (back hit: rump up, head down), the neck 14 / 12 more, the
  lifted legs turned back by half the tip toward hanging; peak at tick 3-4, settled by 30 / 42. species.json MGRU
  slot_frames 0x28 / 0x29. Rebuilt (build_species_batch.py --only MGRU; MMD 101,800 -> 95,608 B; backup
  work/out/backup_species_20261105_1504_mgru); renders: all parts attached in every view.
- Not seen in game: no arena recipe for this build (the Mega Cup pool addresses moved). Disc and exe rebuilt
  together (the exe carries the model sizes).
- Raidramon (also on Garurumon) shows some of the same hanging legs in 0x28 / 0x29 renders; SaberLeomon looks right.
  Not changed.

### 30.91 The Reddit teaser "Digimon World Halloween" (2026-11-06) [me]
The user: "could you make a trailer for the game for me to post to reddit and gain some hype?"; answers: name
"Digimon World Halloween"; show new Digimon & Megas, new moves & finishers, new areas & the Battle Tower; "Make sure
not to spoil diaboromon, but hint at something spooky happening ... Just a couple bangers"; a 30-45 s teaser;
imageio-ffmpeg's bundled ffmpeg allowed for this video.
- **Test hooks (work/native/host/testhooks.c, game/test_hooks_game.c):** `--shot-every N[:FROM[:TO]]` (footage
  without the load), `--trigger N:-ID` clears a trigger (unsetTrigger). g11_test exe only; the play exe gets them
  at its next rebuild (test-only options).
- **Footage (scratchpad maze/runs, ~5 GB, game content: not in the repo):** g11_test, the user's card copied per run,
  `--hd 4 --shot-every 2:A:B --wav` (1280 x 960 at 30 fps; WAV 735.6 samples a VBlank). Scenes: the night market
  (trigger -789 then 782, 22:00, warp 192:0, --seek 1700:9:400: Soulmon "I protected the city..." / "I used to be a
  police officer..."); Rift Chamber 242 and Battle Tower 241 (warp, walk up: the area name boxes); Triceramon's Shop
  240; the Mega Cup vs MetalGarurumon only (warp 1200:223:0, --time 1300:9:0, pstat 3 = 23, pstat 2 = 0, the pool
  DW12_MEGA_CUP_POOL 0x8014D110 poked to 0x0000FECF (207 then the end mark), trigger 37, HOUR 0x80156E28 = 12,
  section 0x36; finisher gauge fighter[0] +0x18 = 0x8015F5C4 poked to 6553700 + Square at 3300 / 4100 / 4900):
  finishers fired 4548 (hit 4620, 1784) and 5283 (5373, 1948), the KO ~6450, "WIN!" 6750-6910. Runs are
  deterministic with the same inputs (four capture runs of the cup logged the same hits). Diaboromon's line kept out
  (the pool without 204; no Keramon resident in frame; the Data Arena not shown).
- **work/tools/make_trailer.py:** the edit (EDIT, BEDS, STING) -> 1920 x 1080 30 fps H.264 (crf 18) + AAC, the 4:3
  picture between blurred copies of itself, Impact / Bahnschrift cards and captions, glitch / tint effects, each
  clip's own audio placed by VBlank, the night market's sound under the cards. `--preview N` writes every Nth frame.
  Output work/out/trailer/digimon_world_halloween_teaser.mp4 (35.1 s).
- 2026-11-06, the user: "Thanks I didnt like it. Let's not make a trailer anymore." Trailers dropped; the footage
  deleted. Left: work/out/trailer/digimon_world_halloween_teaser.mp4 (+ .wav), work/tools/make_trailer.py, the two
  test-hook options (useful for tests).

### 30.92 Cleanup: old builds deleted; what the game weighs (2026-11-06) [me]
The user: "a cleanup sprint ... the game is just way too big now. And I'm talking about filesize."
- **Deleted (the user's pick, "Old test builds"):** 22 old disc builds in work/out (g1_shift, rebuild_unmodified,
  veedramon, veedramon_pass1, veedramon_test, g1_evo, g1_pass1, g1_test, g3_chart, g3_fx, g3_measure, g3_tech,
  g3_test, g3_warg, g8_test, g9_test, g10_test, g11_egg, g11_final, g11_look, g11_tower, g11_vision), their native
  folders (g3_test, g8_test, g9_test, g10_test, g11_egg/final/look/tower/vision) and play_g9_test.bat /
  play_g10_test.bat: ~9 GB. Not ticked, kept: backup_g3_wipe_* (12 x 388 MB), the HD work folders next to the pack
  (~7 GB), city_corruption (2.7 GB), vision_scripts.
- **What a copy for another computer needs:** dw1.exe 10.2 MB + SDL3.dll 5.1 MB + g11_play.bin 442.7 MB (+ .cue) =
  ~458 MB (zipped ~275 MB: the disc 270 MB); the HD pack (work/out/hd/pack, optional; the exe finds it as "hd" next
  to itself) 2.81 GB more (PNGs, no zip gain).
- **HD pack shrink, tested, not applied (the user stopped it):** 14,779 PNGs (tiles 2.27 GB, overlay pieces 0.53 GB),
  all RGB; 5,510 byte-identical copies (414 MB; 812 groups share file names, 122 not: an index alias field would be
  needed in gpu_hd.c). 256 colours: SDL3 3.4.18's SDL_LoadPNG reads INDEX8 PNGs, pixels identical to Pillow's
  (scratch pngtest.exe); Pillow MEDIANCUT + kmeans 2: 48 % of the size, PSNR median 41.5 dB, worst 34.2 (of 300:
  slight banding in a 4x zoom, work/out/hd/quant_check/worst_tile.png); FASTOCTREE 25 % at 37 dB; lossless
  re-compression 98 %; 3x instead of 4x 60 %. Estimate with dedupe + 256 colours: pack ~1.2 GB, game ~1.7 GB.

### 30.93 Raidramon's recoil; Jijimon through the tower story; Reverse Program (2026-11-09) [me + agent]
The user's answers to the to-do list: "sure, same recoil for raidramon", "Jijimon through the tower story - yes",
"Reverse Program: fix", Bits stay (23,000), library skipped, no stun immunity, the floors to be reordered by them.
- **Raidramon (RAID, type 185, on Garurumon):** dw1_mgru_hits.py now takes a bone table per stem (RIGS: MGRU's
  unchanged; RAID: body = the root's children 1, 2, 7, 11, 14, neck 15 (head 25), front legs 17 / 21, hind legs
  2 / 7, front feet 20 / 24, hind feet 6 / 10; he faces -z, y down). work/species/raid_hit_front / raid_hit_back
  .frames.json; species.json RAID slot_frames 0x28 / 0x29. Rebuilt (--only RAID; MMD 98,626 -> 99,334 B; backup
  work/out/backup_species_20261109_2358_raid). Renders [V]: retail-template 0x29 t4 had both hind legs over his back;
  now rump up / head down, all parts attached. In game [V, g11_test, Mega Cup with only 185 in the pool:
  DW12_MEGA_CUP_POOL now 0x8014D130 = 0x0000FEB9, HOUR 0x80156E48]: WarGreymon's hits at 3972 / 4329, shots
  4011 / 4035: he rears back in one piece.
- **Jijimon (jijimon_house.dws for 218, jijimon_house2.dws for 205; lines checked against TEXT_STYLE's 232 px):**
  his talk (after the bear hint, before his usual talk) gives once each, highest stage first, then ends the talk:
  1 win (790; trigger 630 seen) the babies' dark eyes, 3 wins (792; 631) the humming ground, 7 wins (796; 632) he is
  leaving, after Diaboromon (789; 633) "I'm home!". Triggers 630-633 were free (§30.6's list; no use in maps, tools
  or native code). From 8 wins (797) until 789 he is not placed, and Keramon in either house says "Jijimon is gone.
  He packed his things and ran." (before the old 4-win lines).
  - **The scenes that need him [V, code]:** the lost-life / rescue scenes run the house's sections 0x47-0x49 (script
    212 71-73: the egg, the name, "You're back after losing") with dialogue owner 5; they arrive at exit 1 (DOOA /
    MURD call setDeathMap(0xCD or 0xDA, 1)); the door (plaza script 162 section 0x34) uses exit 0. A missing owner
    is unsafe (scriptIdToEntityId returns 0xFF). So G9's runMapHeadScript now writes CURRENT_EXIT to pstat 0xD1 (no
    retail script uses it: every lifted script's pstat ops scanned; not saved, >= 0x23), and the heads leave him out
    only when pstat 0xD1 != 1. While away, "You woke up..." (0x14) keeps its recovery and skips his gesture / line;
    the save machine's first use (0x55) goes straight to its question.
  - **Checked [V, g11_test, the user's save copy, --section to run the talk]:** all five stages' boxes on screen
    with the right speaker (205 for 1 / 7 / back / Keramon, 218 for 3); --log-pos at 8 wins: by exit 0 only Keramon
    (type 202) in 205, by exit 1 Jijimon (117, script 5) too. Not run: an actual death scene during the window.
- **Reverse Program (id 31) [agent; checked by me in game]:** it travels in retail neither: EFE block 31 opens
  windows over the caster, then windows, bits and the hit (tick 43) on the target, all placed by bone 1's world
  position (battle_effect.c:3614, 4289) projected to the screen. Users in the mod: retail's MetalGreymon, Mamemon,
  MetalMamemon, Vademon, Andromon, Giromon, Megadramon, Gigadramon, Tekkamon (tower floor 7's Giromon); no new
  species. Likely what the user saw (2026-10-28, WarGreymon as partner): WarGreymon's bone 1 is a meshless anchor
  leaf, left at (0, 0, 0) before g3_patch_sources.py's GsGetLw for meshless bones (2026-11-01), so the target-side
  windows and sparks landed away from him [I: a scratch sim put them 73-105 px off]. Now [V, g11_test, floor 7 with
  Giromon's moves all 31: DIGIMON_DATA 0x8014E6DC + 0x20D8 poked to 0x4A1F1F1F]: the windows and the hit's sparks sit
  on WarGreymon. No change made.
- **HD tiles for the new screens (the user: "HD backgrounds - sure") [agent; checked by me]:** every map file of
  g11_play's G9 manifest (looks, versions, aliases) against work/out/hd/pack/index.txt: no tile missing (§30.75's
  set covers File City South's looks 0-4, unchanged since, the tower's 10 versions, both chamber looks, the arena,
  TRISHOP, the market's 24 gate versions and originals); the Mega Cup / arena prizes, the market script and
  Greymon's house are script changes, the night / corruption looks palette changes. Missing were 19 overlay pieces
  (CHAMBER 4, CHAMBERO 4, the market gate versions' hedge pieces 11 distinct): made the main pack's way
  (RealESRGAN_x4plus via wsl_upscale.sh, tile 128 / pad 16, grain 0.7 / restore 1.5, 4x) into
  work/out/hd/newmaps_20261109_pack (104 lines, 4.9 MB); in game (3x, DW1_HD_DEBUG, a copied exe / disc) all 19
  found, no load failures; no visible change (these pieces copy the background and gpu_hd.c draws the tile under
  such overlays). hd_tiles.py merge now takes piece lines ("P <hash> <map> <name>": copies .png / .pal, palettes.bin
  if missing, skips lines it has). Merged (index backup work/out/hd/pack_index_backup_20261109.txt; 14,795 -> 14,899
  lines; a second merge adds 0). So the meadow's softness is its own art (§30.75: synthetic grass, a shrunk base);
  the step that would show is §30.75's "ground and bush shadows rebuilt from real retail art pieces".
  Agent's side notes: the old g11_play exe's `--trigger N:-ID` set 65536 - ID (fixed in the source since; the rebuild
  takes it); the Data Arena's falling-data strips (7-9 texels, changing height) cannot be pack pieces; 6 fully
  transparent hedge pieces log as missing (draw nothing); the market with 627 set loaded the gate version [I: the
  market's head recomputes 627 from prosperity, §30.58, so the test's set was undone; expected].
- Builds: g11_test disc + exe (imports KERNEL32 / msvcrt / SDL3 / USER32; work/dw1 clean); g11_play rebuilt after.
- **The tower floors reordered (the user, 2026-11-10: "2, 1, 5, 6, 3, 4, 7 but ... mamemon not metalmamemon, 8 but
  ... metalmamemon not mamemon, 9, 10"):** now 1 Airdramon + Kokatorimon, 2 Greymon + Garurumon, 3 SkullGreymon,
  4 Etemon, 5 Ogremon + Ninjamon + Tyrannomon, 6 Devimon + Meramon (raised) + Birdramon, 7 Giromon + Mamemon,
  8 MetalMamemon + MetalGreymon, 9 / 10 as they were. tower_floors.json (intros rewritten, checked at 232 px) +
  tower_floors.py; the arena versions now group 1-2 / 3-5 / 6-8 / 9-10 (5-8 would be 10 opponents; a version holds
  7). Only screen 241 and TOWER.dws's generated part changed. Stats unchanged: by total HP / offense the order climbs
  (7 is about as hard as 6). Rewards, wins (790-799) and story stages stay tied to the floor number. Checked [V,
  g11_test, the user's save copy]: floors 3 / 5 / 8 announce and fight the right types (148; 154, 175, 132; 149,
  136). This also answers "floors 5 and 6 way too easy" (SkullGreymon / Etemon now 3 / 4).
- **Misses against fast opponents (§30.86's options; the user, 2026-11-10: "opponents speed is penaltied invisibly
  by 20%"):** g11_balance_patch_sources.py --enemy-speed (default 80): dw12HitSpeed(d) (item.c) gives a fighter's
  speed for the hit roll, an opponent's (not ENTITY_TABLE[1]) x 80 / 100; BTL_calculateHitChance and STD's copy
  (STD_applyPartnerStatsToFighter) use it for defender and attacker. The stat, its display and all else stay; VS
  (Battle Mode) retail. DW12_ENEMY_HIT_SPEED (poke 100 for retail). Calculated [I: the formula, integer steps as the
  code]: Infinity Burn (accuracy 79) by a speed-999 partner on a standing opponent: speed 999 37 % -> 47 %, 750 49 %
  -> 57 %, 500 61 % -> 66 %; four misses in a row at 999: 16 % -> 8 %. Checked [V, g11_test]: both hit rolls call it
  in the built source; DW12_ENEMY_HIT_SPEED (0x80156208) reads 0x50 in a Mega Cup fight (WarGreymon vs
  MetalGarurumon, 10 attacks each, no crash). Not measured: the hit rate itself (the hit log records attack objects,
  which exist before the roll).
- The hole after Diaboromon: the user did not like the first ideas (heal, egg, spring, dungeon, fishing, monument,
  echoes); a second set offered 2026-11-10 (WaruMonzaemon freed, Shadow File City, the tower falls in, trick-or-treat
  well, the whispering hole, ghosts of past partners, leftovers that re-corrupt, a sealed door, the partner
  remembers). Waiting for their pick.

### 30.94 The meadow's bottom hedge; WaruMonzaemon less corny; the tower's facing; SkullGreymon +10 % (2026-11-10) [me; line summary by an agent]
- **The meadow (the user, screenshot of File City South's bottom: "looks a little bit fucked no?")** [V]: in the base
  recipe (fc_south.json) the bottom patch from the market's right hedge was cut flat along its top (a straight dithered
  line), the next patch (the market's bottom-left corner, flipped market x 0-170) brought that picture's frame edge with
  its cast shadow (a dark square with a hard left side), and the patch over the old south path dithered along the
  picture's last row (its poly's bottom edge counted as an edge; the zoom's outpaint then copied it: a dotted line in
  HD). Now: the corner patch is out; the flat cut sits under three strips of the market's own low bottom hedge (natural
  treetops; classes trees only, so the lawn shows between the tops), one of them filling the hedge's notch; the path
  patch's poly reaches below the picture; a wall (250, 562, 155, 40) keeps the cells under the new treetops blocked
  (walkable cells as before except one at the hedge's edge, cell (45, 80), now blocked). Previews:
  work/out/meadow_check_20261110 (try_now / try_v2, looks_bottom_before_after.png). make.py rebuilt looks 0-4 (6.5 min;
  backup work/out/fcs_looks_backup_20261110): blocked / rim / ring / door cells and arrivals identical, pixels above
  y 400 changed only at dither level; every tile hash changed (the palette fit is global), so the meadow's HD tiles were
  remade for all five looks (hd_looks.py prep / upscale / compose, work/out/hd/fcs_hd_20261110).
- **WaruMonzaemon (the user: from his arrival in the city until the tower is done, "a bit too corny when he mentions
  'him' or whatever and the laugh. Please make it a bit more unsettling")**: market.dws section 0x0F (both versions by
  270), FCS01.dws section 6 (60-69) and @w70 (the opening): every "Hahaha!" out, calm and too knowing instead ("So
  you're the Tamer who brought this city back. I've been watching you.", "Put your hand on the grass. Warm, isn't it?
  It never used to be.", "I'll be inside. Take your time. Everyone comes in eventually."); "Something old is down there
  ... It just loves to watch" out. His laugh animation (slot 0x30) is out of both scenes (DELAY 20 instead: he just
  looks at the Tamer). For one voice, TOWER.dws's welcome and goodbye lost their "Hahaha!" too. Jijimon's hint (both
  houses): "He knew your name before I said it. Hmm... I didn't care for that one bit." (the user rejected "And where
  you sleep"). Every box measured with dw1_text.line_px (at most 193 of 232 px). Runs [V, g11_test, copies of the
  user's card]: the fountain scene at 55 (270 cleared) and the opening at 70 show every new box in order, he walks up
  the ramp into the tower, no crash. Not run: the met version (270), the 60-69 talk, Jijimon's hint (text only).
  CHAMBER.dws (after the tower) still laughs and says "He needs one more meal": offered, not changed.
- **The tower's fights (the user: the partner faced away from the opponents at the start)** [V]: the warp's arrival
  (exit 1, rotation 2048) turns only the Tamer. TOWER.dws @fe_fight now sets the partner and the Tamer to rotation 2048
  (ENTITY_SET_ROTATION, op 0x4D) and waits for both before "Floor N! Fight!". Run (floor 1): the partner's back to
  the camera, facing Airdramon and Kokatorimon, at the text and at the battle's start.
- **SkullGreymon (floor 3; the user: "Buff skull greymon in the battletower 10% in all stats")**: tower_floors.json
  "set" HP 6380, MP 5280, Off 715, Def 374, Spd 418, Brn 165 (retail record screen 221 slot 0: 5800 / 4800 / 650 / 340 /
  380 / 150; Bits unchanged); tower_floors.py rewrote screen 241's versions (both the normal and the purple copy).
- **The Diaboromon line (the user, 2026-11-10):** the stages were wrong (Tsumemon is an In-Training); the line becomes
  Kuramon (Fresh, new; the user's kuramon.glb, repo root, git-ignored) -> Tsumemon (In-Training) -> Keramon (Rookie) ->
  Infermon (Ultimate, skipping Champion) -> Diaboromon (Mega). Not started. An agent's summary of today's rules (checked
  by me where it contradicted what I had said): levels Fresh 201 / Rookie 202 / Champion 203 / Ultimate 204 (the mod
  has no Mega level: every "Mega" is level 5 on the type lists of G11 balance, the Mega Cup and the test menu); the play
  build's evolution items 0x5C-0x5F give Tsumemon, Keramon, Infermon, Diaboromon on any partner (PLAN's "the items do
  not cover the new types" was out of date); level 5 has no timed evolution (partner_impl.c: Fresh 6 h, In-Training
  24 h, Rookie 72 h, Champion 144 h), so an Ultimate Infermon would never become Diaboromon by itself: that step needs
  a rule of its own. The agent also reads lives as refilled only at a rebirth / new game (evolution.c), against PLAN's
  "refilled at every evolution" [not checked by me].
- **Library (brainstorm, PLAN.md):** knowledge fragments over the island; a jobless resident tells a couple of
  Champions' requirements by day and later runs the library (Ultimate and Mega pages by the fragments).
- **SkullGreymon checked in a fight [V]:** floor 3 on g11_test (copy of the user's card): his entity holds Off 715,
  Def 374, Spd 418, Brn 165, HP / MP 6380 / 5280 (a --peek of NPC_ENTITIES at 0x8017794C); both arena versions in the
  G9 container carry the record (the retail 5800 / 4800 pattern is gone).
- **"Look into the green light again?" the first time; "level 6 and nothing in the city"; "level 7 didn't play the
  evolution scene" (the user, replaying the tower on their old save)** [V, their card of 17:07 read in a hidden run]:
  the save had 781-783 (visions seen), 789 (Diaboromon beaten), 765 and 717 set from the first run; the F1 Tower floors
  / Tower story rows reset 790-799, 788 and 767 only. With 789 set every city effect (g11_city, market, plaza, Jijimon)
  is off; with 781-783 set the crack plays nothing by itself and X asks "again?". devmenu.c set_tower_floors now, on a
  change of the count, clears the visions of the new count's tier and later (780 + tier - 1) and Jijimon's lines of its
  stage and later (630 from 1 floor, 631 from 3, 632 from 7), and whenever the count is below 10 clears 789, 765, 766
  and 633 (the final area not done). For their save: F1 -> World -> Tower floors, Left then Right.
- **"Parts of the cracks are fuzzy and not sharp"** [V, crops in work/out/meadow_check_20261110/crack2_*]: the model's
  own upscale of the look (A) has sharp fissures; compose blended A with the base's grass (soft seam: a 9-texel minimum
  filter and a gaussian of 4) wherever "changed" was low, and stages 2-4 never counted their cracks as changed (only
  stage 1 does; stage 2's arms outside the slabs and stages 3 / 4's rim cracks are drawn on the ground first): a third
  of the dark crack pixels in look 2 had changed 0. Now each stage also returns "marks" (where it drew cracks; make.py
  does not read it, so the game's 1x pictures are unchanged: prep's sources compared by md5), prep saves them, and
  compose takes A inside a crisp outline (marks > 0.25 at 4x, a 0.7-texel seam). A first try from the picture's own
  difference to the base caught the looks' regrade (17 % of look 2) and then dark leaf edges (9 %): dropped.
- **MetalGreymon's sleep ("he just falls")**: asked the user which one; WarGreymon's slot 0x09 is the generated
  "lie:100" (an eased move from his idle into DW2's knockdown pose), MetalGreymon's is retail.
- **HD tiles for the new looks [V]:** extract (scratch fcs_extract.py: hd_tiles.extract_map read from the G9 container;
  g11_test's and g11_play's FCSOUTH tiles and palettes identical), prep (twice: the second with the marks; sources
  identical by md5, so one GPU upscale), compose, pack (100 tiles), merge (index backup
  work/out/hd/pack_index_backup_20261110.txt). Two merge faults found in game (g11_play, 3x, DW1_HD_DEBUG): (1) merge
  kept an existing folder's palettes.bin, and gpu_hd.c recolours a tile through it: the new tiles under the old looks'
  palettes put bright green speckles all over the ground; (2) a new folder per palette set, NAME_2, was skipped:
  gpu_hd.c's ArtMap.name holds 15 characters ("MAP16_FCSOUTH4_2" is 16). hd_tiles.py merge now puts tiles whose
  palettes differ from the existing folder's into NAME_2, NAME_3 ... (dropping "MAPnn_" when longer than 15: the pack
  now has MAP16_FCSOUTH_2, FCSOUTH1_2 ... FCSOUTH4_2). Index restored from the backup and merged again: the pack loads
  256 maps, no tile without a picture by day (look 4) and at night (look 1 after F1 -> 2 floors), colours right.
  Left over (unreferenced, not deleted): the first merge's 100 PNGs in MAP16_FCSOUTH*/ and the too-long
  MAP16_FCSOUTH1_2 ... 4_2 folders; work/out/hd/pack_index_bad_20261110.txt.
- **g11_play rebuilt (2026-11-10 17:47-17:50):** backup work/out/backup_g11_play_20261110_1747; imports SDL3 /
  KERNEL32 / msvcrt / USER32; SkullGreymon's record twice in its container; the user's save loads (day 21, screen 192,
  WarGreymon 198).
- **Diaboromon on the roof only after his vision (the user: "The player is able to see diaboromon before the evolution
  scene since the diaboromon on jijimons house is before")** [V]: the four roof rows (npc_overlays, plaza 168-179: him
  standing and his reveal) need 783 (the Infermon -> Diaboromon vision seen) besides 798 ("also": [783]). Asked about
  the rest: the purple meadow and tower room already come at 9 wins (798); the way in (Enter?, WaruMonzaemon leaving
  the tower) stays at 10 wins (the user: "Keep it at floor 10"). Runs (g11_test, plaza 168, 798 set): 783 clear, no
  type 204; 783 set, Diaboromon there.
- **"The fight doesn't start" (Data Arena, the user's WarGreymon)** [V]: DATAARENA.dws's talk walked the partner to
  (-500, -500) and waited for him; collision boxes are squares (map.c entityIsInEntity: |dx| and |dz| both under the
  two radii), Diaboromon 206's radius is 444 and WarGreymon's 147, so the spot was inside the boss's box: the partner
  walked in place there forever (also why he never turned to face him). Now the partner walks to (0, -1000), in front
  of him, and the Tamer to the near left corner (-950, -1350) (the user: "our character needs to fuck off to a
  corner"), both at once, then both face him; the view's centre 500 in front of him. During the battle the game itself
  puts the Tamer behind the partner (about (25, -1740), the view's bottom edge). Run: the walks end, START_BATTLE at
  VBlank 1881, the fight under way (game state 1, both sides taking damage).
- **The arena's camera zoomed out (the user: "Maybe we can zoom out the camera a little bit?")**: dw2_room.py arena
  with --proj 820 (was 952; everything about 14 % smaller), the rest of the command as before (it reproduced the old
  picture byte for byte at 952 first); screen.json differs only in the palettes (refit), the projection and view.vrz
  (-182 -> -181); collision identical. Old folder kept: work/out/final_area/DATAARENA_backup_20261110; previews
  work/out/final_area/zoom_try. HD tiles redone (extract from the G9 container, RealESRGAN_x4plus on the GPU, grain
  0.7 / 1.5, pack, merge: the new palettes went to folder DATAARENA_2; index backup pack_index_backup_20261110b.txt):
  in game (3x) no tile without a picture, colours right; the 128 "not in the pack" lines are the falling-data strips,
  as before (they cannot be pack pieces).

### 30.95 The Rift Chamber's fight view; Diaboromon further back; walk targets on square corners (2026-11-11) [me]
- **The user (screenshot of WaruMonzaemon's fight): "camera position isn't good ... look at the black bar of waste
  area. Also it's a bit cramped."** [V]: the fight's view followed the Tamer at (0, -800), near the room's front edge,
  so the dark void below the room filled the screen's bottom. final_chamber.json camera: projection 1150 -> 1000
  (about 13 % smaller), look [0, 520] -> [0, 420] (a try at 900 and 5 tiles high left a big void under the room: scratchpad only). Collision: 4 cells differ (column edges, the "wrongly covered" check; the pad, the band,
  the plate and the dais as before). Old folders: work/out/final_area/CHAMBER(O)_backup_20261111. CHAMBER.dws @fight:
  the view's centre fixed at (0, -150) (between him and the partner: its bottom at picture y 414 of the room's ~425),
  the partner to (50, -550) in front of him, the Tamer to (-850, -750) (clear of the pad, the entrance band and the
  plate's step-on circle), all three face each other. Runs (g11_test): the first meeting (section 60 with presses),
  the rematch (talk), both into the battle; the view stays inside the room. Not changed: at the landing (arrival 0,
  (0, -1450), the room's very front) the camera still shows the void below (offered: the landing further in).
- **"Diaboromon should be a little further back" (Data Arena)**: dw2_room.py arena --boss-z 0 -> 500 (screen.json:
  only his record's z; picture and collision byte-identical); DATAARENA.dws: his first walk ends at (50, 550), the talk
  centres the view at (0, 0), the partner goes to (50, -450), the Tamer to (-950, -850). Runs: the first visit's walk
  and the talk into the battle.
- **Walk targets on a corner of four squares never end [V]:** tamer.c tickEntityWalkTo ends a scripted walk when the
  walker's 100-unit square (getModelTile) is the target's; the Tamer heading for (-900, -800) stopped at (-892, -806)
  and hopped across the corner for ever (the chamber's first try). Every new target in both fights is now a square's
  middle. (Older targets in other scripts were not reviewed for this.)
- **HD:** the chamber's two looks (48 tiles, 45 new: folders MAP17_CHAMBER_2 and CHAMBERO_2) and their 8 overlay
  pieces (scratch chamber_pieces_extract.py = hd1109/newpieces_extract.py on g11_test) remade (RealESRGAN_x4plus, grain
  0.7 / 1.5) and merged (index backup work/out/hd/pack_index_backup_20261111.txt); in game (3x) no tile or piece
  missing in either look.
- **"Sometimes attacks don't really connect ... it just has no effect"**: not changed; explained (§30.86 / §30.93):
  against the bosses' speed 999 Infinity Burn still hits a standing opponent about 47 % of the time after the 20 %
  penalty, and a Digimon reeling from a hit cannot be hit again for a moment (retail). Options offered: opponents'
  speed at 50 % (about 6 in 10 hit), a floor of about 3 in 4, or leave it.

### 30.96 The Rift Chamber's landing: 200 further in, the jump sets the camera, the partner beside the Tamer (2026-11-12) [agent]

- **Why moving the landing alone could not do it [V]:** the game centres the view on the Tamer and stops it at the
  picture's edges (map.c initializeDrawingOffsets / cameraIsAtEdge: camera y 0 .. 512 - 240 = 272). The chamber's
  picture (6 x 4 tiles, projection 1000, look [0, 420]) has the room's near edge at row 424 (both looks), so any view
  centred on a point nearer than z -300 shows the void; at the old landing (0, -1450) the view sat at the bottom
  stop, 87 rows of 240 void (measured in the shot). Before the entrance band (z -1200) the best a landing can do
  alone is 74 rows; past it the first meeting would not start.
- **Changed:**
  - final_chamber.json arrival 0: (0, -1450) -> (0, -1250), rotation 2048 as before, exit target 239:3 as before;
    'view' [0, -250] (the jump's camera, used only by the check pictures); the check chars and the note updated.
    final_chamber.py --stage rebuild: both folders byte-identical except arrival 0's spawn_z (picture, collision,
    overlay pieces, palette unchanged: the HD pack's tiles still match); the two screen.json copied in.
  - CHAMBER.dws section 0xFE (the jump only, inside IF pstat[0xDF] == 1): MOVE_CAMERA_TO 1 tick (0, -250) +
    WAIT 0xC8 before the Tamer is lifted (the move takes the Tamer's height as the point's): the view's rows 181-420,
    the room's near edge just inside; it happens on the black frames before the fade-in (no visible jump). The partner
    is moved, while up out of view, to (400, -1250) facing 2048, so he drops beside the Tamer (the game puts him 200
    behind, z -1450: in the new view his feet were at row 215 and a big partner was cut by the screen's bottom).
  - final_chamber.py: window() takes 'lift'; the check sheet uses an arrival's 'view' when it has one.
  - Backups: work/out/final_area/maps_backup_20261112/ (final_chamber.json, CHAMBER.dws, tools/final_chamber.py),
    CHAMBER_backup_20261112, CHAMBERO_backup_20261112.
- **Clear of the cells [V, collision.png]:** the landing's cell (x 0..100, z -1300..-1200) is plain floor; the band
  (60) starts at z -1200 (nearest band cell centre 112 away); the plate's circle (61) nearest centre 602 away (its
  cells from z -700); the pad (110) nearest centre 1365 away; the dais / ramp / sealed X cells from z 300. The
  partner's spot (400, -1250) is plain floor. The landing animation (PLAY_ANIMATION 0x0E) slides the Tamer ~90 forward
  (z -1160, inside the band) and back to -1250 before the script ends; step-ons only fire in Tamer state 0
  (tamer.c checkMapInteraction), and the runs show no trigger until the first press.
- **Only one way in uses arrival 0 [V]:** FCS01.dws @enter (WARP_TO 0xF2 0, sets pstat 0xDF). Arrival 1 (the
  arena's exit) and 2 (after the win, a script warp with 0xDF = 0) are unchanged and skip the new camera.
- **Runs (g11_test, copies of the g11_test save, the jump from the crater at 10 wins):** sealed look: fade-in already
  on the new view, the drop, both standing in view, 0 void rows (before: 87); one step up starts the first meeting
  (the four lines, both walks, the fight's view, BATTLE). Open look (765, 766): same view, 0 void rows; walking up,
  down to the front, left and out by the pad to 239:3. Return after a loss (766): the landing view, the taunt, the
  plate's centre into the fight. 3x HD shot of the sealed landing: no tile missing. Disc problems 0; exe 0 files
  recompiled (script / map data only), imports KERNEL32 / msvcrt / SDL3 / USER32.
- **Still showing the void [V]:** after the return visit's taunt ("Back for more?") section 60 moves the camera back
  onto the Tamer (MOVE_CAMERA_TO_ENTITY 0xFD) on the band: 62 rows of void until he walks up; and walking to the
  front edge the view follows him down towards the bottom stop (a thin strip seen at z -1550 in the open-look run;
  about 22 rows by the camera maths [I]). Options (not done): the
  taunt's return to the landing's camera (0, -250) (fine near the middle; a Tamer who crossed the band beyond about
  x +-1300 would be out of view), or a game-code stop for screen 242 at camera y 185 (map.c: the three bottom
  clamps; no void anywhere in the room).
- Pictures: work/out/final_area/landing_20261112/ (before / after, both looks, 2x; the sealed landing at 3x HD; the
  view after the return taunt).

### 30.97 WarGreymon's sleep: what was weird, two drafts (2026-11-12) [agent]
- The user: "Sleep animation for WarGreymon is weird." (asked first: WarGreymon's, not MetalGreymon's).
- **Which slots sleep uses [V, partner.c]:** sleepy (condition & 1): the loop 0x11 (updateConditionAnimation) and the
  slow walk 0x03 when following (setPartnerSlowWalking). Going to sleep (triangle menu option 6, partnerSetState(3),
  partnerTickSleep): walk 0x02 to the Tamer until within 2.5 radii (getPartnerTamerCloseness; 367 units for him), idle
  0x00 while the Tamer plays his anim 8, then 0x0B (praise) to its end, then 0x09 until frameCount-5, fadeToBlack(40)
  while 0x09 runs on and holds its last frame, the save menu, then the idle 0x00 with fadeFromBlack(40). There is no
  waking animation: he pops back to standing under the black. Retail 0x09s: 21-83 frames, one-shots (Shellmon has a
  finite loop), most with the sleepy cry 0x330, many with root motion (MetalGreymon 180 forward).
- **What he played [V]:** out/species/WARG/WARG.MMD (byte-identical to the copy in g11_test's DW12NPC.BIN at +0xe3c800,
  the 2026-11-11 build). 0x11, 0x03 and 0x0B are his own (dw1_warg_anims.py; 0x0B ends on the idle's first frame).
  0x09 is the builder's "lie:100" spliced 2026-11-01 (§30.79): his idle eased bone by bone (local turns slerped,
  offsets lerped) into DW2 anim 100's last pose (the knockdown) on MetalGreymon's 41 frames, with MetalGreymon's root
  records and cry (frame 12).
- **What is weird [V, dw1_anim.play renders; and in game]:** frames 0-5 standing; 6-26 he falls backwards stiff as a
  plank (pelvis 384 -> 112 high), pivoting at the hips, so his feet sink into the floor (up to 100 units at f18, the
  shins too) and skate 340 forward; 26-33 MetalGreymon's root motion slides him 180 further forward on his back; held
  from 33 flat on his back (the chest facing straight up), legs straight and splayed (ankles 366 apart), toes up, the
  Brave Shield's halves 24-27 and his +x arm 34 under the floor, his feet 507 forward of where they stood (each ankle
  travels 525-530 units over the floor in the clip); the fade starts at f36.
  - In game [V]: g11_test hidden run on a copy of the user's card (work/out/backup_g11_play_20261111_2229/card1.mcd),
    `--partner 1300:3` (partnerSetState(3)), shots every 9 VBlanks: the camera looks at his front over the Tamer, who
    stands just in front of him; he tips back and his legs slide forward on either side of the Tamer, ending
    straddling him, fade from about VBlank 1590 (work/out/warg_sleep_20261112/ingame_current_g11_test.png).
  - [I] §30.79 sent species whose knockdown ends "on the back" (a 150-180 degree body turn) to the template's sleep;
    lying on the back from standing is a 90-degree tip backwards, so he was not caught.
- **Drafts (not built in; the user picks):** work/tools/dw1_warg_anims.py `--sleep` (SLEEPS "side" / "sit"; a plain
  run leaves them out) writes work/out/warg_sleep_20261112/frames/warg_sleep_{side,sit}.frames.json: 51 frames (the
  builder re-times the cry 12/41 -> 15/51), a still root (the file's own root track: no slide), starting on the idle's
  first frame (0x0B's last: identical values). Both: a yawn with a stretch (head back, shoulders up, arms out and back,
  well below shoulder height; 3-15), a slump (15-21), down into a squat (17-26), then
  - "side": he sits down sideways onto his hip behind his feet (the body 60 back) and rolls onto his right side, knees
    drawn up (25-36), the lower arm on the floor by his head, the upper one along his side, settles (36-40); the Brave
    Shield's halves swing shut behind his back as he lies (left as they are, the upper half stood up like a fin and the
    lower one lifted him off the floor). Posed upright, then the whole body rolled about a point on the floor beside
    the lower foot and set down on its lowest point. Lies across, his head 690 to his right.
  - "sit": back onto his seat (hips 110 back; the drop solved so that it just touches the floor at the end, the hips
    raised wherever it would go under on the way down), the feet shuffling 25 / 20 forward one after the other
    (lifted), knees up, both arms laid over the knees, the head sinking onto his chest.
  - Then one slow breath (40-50) ending on the rest pose (the game holds the last frame); the fade starts at f46.
  - The Tamer stands within 367 in front (and no closer than the collision boxes allow, 147 + 100; his radius is 100,
    DIGIMON_DATA[0]); the idle's claws reach 188 forward: the drafts reach at most 218 (side; 150 at rest) and 214
    (sit; 212 at rest). The first tries reached 296-312 (arms laid over the knees in the squat, the feet stepping 105).
  - Checked on the encoded clips (the builder's own slot_frames_blob against slot 0x09): no point more than 3 units
    under the floor in any frame (now 100), the planted feet still (only the roll's start and the lifted steps move the
    ankles near the floor: 18-26 units over the clip; now 525-530), 0x0B's end and 0x09's start equal. Side 5,308 B,
    sit 4,616 B (now 1,686 B), max error 6.7 / 4096 of a turn and 1.7 units. A dry splice into a scratch copy
    (species_slot_splice.py WARG.MMD WARG.MMD 0x09=FILE): 125,908 / 125,216 B (now 122,286), the other 54 slots
    byte-identical.
  - Not a kneel: his feet reach 203 ahead of the ankle, and a kneel's toe-down turn dug them about 60 into the floor
    (first try). No pillow under the head: his arm and gauntlet are one bone (10 / 14), no elbow.
- **Previews (work/out/warg_sleep_20261112):** current_0x09.png, proposed_side.png, proposed_sit.png (every 3rd / 4th
  frame; a 3/4 view from above, a side view, the front; a checker floor at y = 0, parts under it red),
  held_compare.png (the held poses side by side), compare_now_side_sit.gif (20 fps), ingame_current_g11_test.png.
  New tool work/tools/anim_sheet.py (slots of a built species or frames files as contact sheets / a GIF, numpy + PIL;
  `--encode SLOT` runs frames files through the builder's encoder first; reads the type tables from games/dw1, since
  work/dw1's sources are patched while a disc builds).
- To build after the pick: regenerate into work/species (`python -P -E work/tools/dw1_warg_anims.py
  work/out/species_ref/WARG work/species --sleep` writes both files), species.json WARG slot_frames "0x09": the chosen
  file, then species_slot_splice.py 0x09=FILE (keeps the file's root track and re-times the cry) or a full build.
- Unchanged: 0x11 / 0x03 (his own, fine in renders). A plain dw1_warg_anims.py run still reproduces 30 of the 31
  work/species/warg_*.frames.json byte for byte; warg_giga_destroyer (unused since 11-04) differed already.
- Not verified: the drafts in game (no build); lying across, the side draft could clip into walls or furniture in
  tight places (his head 690 to his right; the current one ends 600 forward).

### 30.98 Research: the Library (2026-11-12) [agent, read-only; nothing built]

The user (2026-11-10 brainstorm, PLAN.md "Library"): a jobless resident tells a couple of Champions' requirements (a
different pair by day) and dreams of a library; later he runs it; knowledge fragments spread over the island unlock the
Ultimate and Mega pages; raised Digimon show soft-worded requirements, the others a vague hint.

- **Residents [V scripts, agent's table checked in parts by me]:** 50 recruits (devmenu_game.c RECRUITS, trigger 200 +
  type) plus Triceramon (771, unreachable now: only F1 sets it, the shed is out of the meadow picture) and
  WaruMonzaemon. With no function beyond prosperity and the arena pool: Betamon (market rec 2, jobless once an Item
  Shop clerk joins), Kokatorimon (plaza, 04-08; gone 796-789), Leomon (207 ROOM12 rec 1, talk 167:0x6; no mod change),
  Andromon (plaza, rare), Bakemon (market, gibberish), Elecmon (market; Keramon 793-789), Ogremon / Megadramon (market;
  records reused by Soulmon, WaruMonzaemon, the drilling Drimogemon), Sukamon (plaza night), Nanimon (211, no talk
  section), Monzaemon (206, an empty suit). Not in the city: Kuwagamon, SkullGreymon, Seadramon, Etemon, Kabuterimon.
  Information-only: Ninjamon, Coelamon, Shellmon, Kunemon (Myotismon from 797), Angemon (Devimon from 798), Gabumon.
- **Library rooms [V screen data]:** screen 64 YAKA24 (Grey Lord's Mansion) is a book room in retail (shelves on three
  walls, script 62: "Any books I can read? / No. None I can read.", press-X 0x51 the cool-cover book trap, 0x52 the
  way out); 63 YAKA23 a study (desk, shelves, windows; exits to 53, 62). Both indoor, no NPC data (a g9 `copy` needs
  `"entry": {"npcs": true}` and a librarian record). Free screen rows: 244-246, 250-252 (239-243 taken). 211 ROOM02
  (Item Keeper, already a mod override) has a ladder on its back wall: a press-X near it could lead up to the library
  without new outdoor art [I: the nearest walkable cells to check with map_paint].
- **Triggers [V typed retail ops, C sources, mod .dws / patch sources / devmenu, 2026-11-12 19:55]:** free 634-639,
  642-649 (14) and 769. 641 was taken today (FCS01.dws: the 4th vision seen, the Diaboromon restage); 770 is the old
  city speech (old saves may hold it). Raised flags: 512 + type (types 1-62), 721 + type - 180 (types 180-223; Kuramon
  210 = 751); set by the evolution scene (evl.c:1469), hatching (reincarnatePartner) and New Game (main.c:3875).
  Scratch pstats (not saved): 0xE4-0xEF unused by retail typed ops and the mod's scripts / C [I for BYTES-only ops].
- **Script VM [V decomp]:** SELECT (op 0x10: count byte, a jump per line, then the text) draws in the dialogue box: 3
  lines under a speaker, 4 for the narrator (retail menus: 2-3, and 4 only with owner 0xFF); paging = a "More" line
  that jumps to the next SELECT (TOWER.dws does it). Text is static script bytes; run-time inserts are only
  showTextbox's codes: {04xx} a pstat as a number, {07xx} a Digimon name from a pstat, {08xx} technique, {09xx} item,
  {05}/{06} Tamer / partner, money, merit, cup names. So each page is pre-written per Digimon (a build-time
  generator keeps it in step with the data). Day: STORE_DATE 0x69 writes year / day / hour / minute to pstats
  0x69-0x6C (retail map heads do it before their hour tests): pstat 0x6A = DAY 0-29, SWITCH 0x6A with 30 targets
  picks the day's pair; STORE_RANDOM (op 0x24) for a per-talk pick. Another script: JUMP_TO_FILE (op 0x17, as the
  TRICUST scripts hand back) both ways; MAP_SCRIPT_BUFFER is 0x4000 per script.
- **work/tools/library_hints.py** (stdlib): games/dw1's retail EVOLUTION_REQS / EVOLUTION_PATHS / levels / names /
  evolution items plus g4_proposal.json as g4_patch_sources.py applies it (G1's Betamon -> Veedramon, rows by
  req_row incl. the flags 0x01 battles at most, 0x02 happiness below, 0x10 care at most, 0x20 all four, 0x40 care and
  weight not checked (today's restage)), species.json "hidden" off the shelves; cross-check against a staged build
  tree (default work/native/build/g11_test/src, Oct 31): every row equal except the 5 the Diaboromon restage changed
  today (Tsumemon In-Training, Keramon's row, Infermon Ultimate, Diaboromon 0x62, Kuramon new). Code-only evolutions
  by hand with sources (Kunemon's bed, Numemon at 96 h, Sukamon's filth gauge, Nanimon on scolding, Vademon after 10
  days, the wake-up chances of Airdramon / Ninjamon / Monochromon, Coelamon, the Factorial Town remodel, MetalGreymon's
  upgrade, the eggs). Output work/out/library_20261112/hints.txt (+ .json): 87 Digimon (Fresh 6, In-Training 6,
  Rookie 20, Champion 35, Ultimate 15, Mega 5: WarGreymon, SaberLeomon, Phoenixmon, H-Kabuterimon, Diaboromon), the
  raised page (narrator boxes, at most 4), the hint (one speaker box), the resident's 16 day pairs; checked with
  dw1_text.py's widths: 0 lines over 232 px / 31 units. Text: 44 KB (Champions 19.9 KB: two scripts), the resident's
  lines 7.4 KB.
- Retail quirk found [V decomp rows, flags 0]: Mamemon, Giromon and Piximon need at least 15 care mistakes (not at
  most); the pages say "lots of mistakes". The Phoenixmon / H-Kabuterimon / MegaSeadramon rows' bonus includes
  "never fought" (battles at most 0, flag 0x01).
- Proposal (for the user): librarian Leomon; the library a copy of YAKA24 up the Item Keeper's ladder; 10 torn pages
  (two Ultimate / Mega pages each) at press-X spots in 10 areas; the library opens when 3 pages are brought; details
  and questions in the agent's report.

### 30.99 The Diaboromon line's restage: today's rules, what it touches, Kuramon's first look (2026-11-12) [agent]

The user (2026-11-10, PLAN.md "Diaboromon line"): Kuramon (Fresh, new) -> Tsumemon (In-Training) -> Keramon (Rookie)
-> Infermon (Ultimate: the one Rookie that skips Champion) -> Diaboromon (Mega). Nothing in the game changed yet.

**Today [V: g4_proposal.json, g10_line_patch_sources.py, evolution.c, partner_impl.c, evl.c, dooa.c]**
- Levels: Tsumemon 201 Fresh (1), Keramon 202 Rookie (3), Infermon 203 Champion (4), Diaboromon 204 Ultimate (5; the
  mod's Megas are all level 5, DW1 has no 6th level).
- Egg: a Numemon (11) that dies with 0 lives: `rand() % 100 < 20` (g3_build --egg-chance, default 20) gives egg slot
  5 (near-black, purple stripe, TAMA.TIM row 499), `REINCARNATE_BABY_TYPE[5]` = Tsumemon, Botamon's hatch stats
  (90/110/10/11/9/10 + the usual inherited share). Old age with lives left: the box, no secret egg.
- Timing (tickConditions): Fresh at 6 h -> getFreshEvolutionTarget (Tsumemon -> Keramon, fixed);
  Rookie from 72 h -> getRookieEvolutionTarget (Keramon's list: Infermon only), at 96 h with no match Numemon;
  Champion from 144 h -> getChampionEvolutionTarget (Infermon -> Diaboromon), no fallback. Level 5: no check.
  evoTimer resets when the level changes (evl.c). Correction (2026-11-12, later the same day) [V clock.c, map.c]:
  the check is not hourly: once the timer is reached it runs every game frame while game time runs, the partner is
  idle in the field (state 1) and the Tamer free (isInDaytimeTransition is 1 outside the 25-frame palette fades);
  the hour after waking up (HAS_IMMORTAL_HOUR, set by handleSleeping) skips it. NOTES §15's "on the hour" is wrong.
- Requirements: Infermon: Def 300, MP 2000, care <= 2, 55-65 kg, discipline >= 95; Diaboromon: HP 4000, Off / Def /
  Brn 400, care <= 10, 25-35 kg, happiness < 0. Both flag 0x20 (all four parts, not 3 of 4); Diaboromon flag 0x02
  (happiness below the value, stored 0). Care mistakes, battles and weight reset at each evolution; start weights
  from the templates' RAISE_DATA: Keramon 15 kg (Patamon), Infermon 30 (Kuwagamon), Diaboromon 30 (SkullGreymon).
- Side rules on Infermon as a Champion: Vademon (handleSpecialEvolutions mode 3: level 4, evoTimer >= 240, 50 %; run at
  hour 360 and after partner state 3); Nanimon / Sukamon as for everyone.
- Gains (evl.c): per stat, below the row -> the average of the two, else + row / 10; Keramon Patamon's row (500 / 500
  / 100 / 50 / 50 / 100), Infermon 2000 / 2000 / 150 / 250 / 150 / 150, Diaboromon 5000 / 4000 / 600 / 600 / 500 /
  600 (proposed). Items (HAS_USED_EVOITEM): no gains, no lifetime bonus.
- Lifetime: 360 h at the hatch; +96 h whenever the new form is level 5 (evl.c), so today only at Diaboromon; with
  happiness < 80 every 4 game hours costs (80 - happiness) / 50 + 1 extra (happiness -1: 1.5x as fast).
- Evolution items (g11_play items.lua, read only): 0x5C North Star Tsumemon, 0x5D Red Shell Keramon, 0x5E Hard
  Scale Infermon, 0x5F Bluecrystal Diaboromon, any partner.
- Elsewhere: chart (Tsumemon in the Fresh column on Keramon's row, Infermon the 36th Champion, 6 columns);
  visions (FCS01.dws tiers 0-3 / 4-6 / 7-8 / 9-10 wins: egg 205 -> 201, 201 -> 202, 202 -> 203, 203 -> 204, literal
  types in the script; g11_vision VISIONS table); city (g11_city: Fresh 1/15/29/43 -> 201 from 790, In-Training
  2/16/30/44 -> 202 from 793, market Tsunomon 201 then 202, Elecmon 140 -> 202); roof scene and V-pet sprites (204);
  Data Arena boss DIAX 206; Mega Cup pool (204 an opponent, not an entrant); g11_balance MOD_MEGAS (DIAB); test menu
  (Lives, lose all lives, Mega line, tower-floor labels "Tsumemon" / "night, Keramon"). Tower floors: none of the line.

**What the restage needs [V code reading; I where said]**
- Kuramon: next free type **210** (species.json has 29 entries, 181-209); append it (inserting would renumber 201-209:
  saves, FCS01's literals, raised flags). Limits: raised flags 0x2D1 + (type - 180) up to type 223 (210 -> trigger
  751); chart icon cells 28, 26 used with Kuramon; --evo-item-test gives it item 0x60 (Ice crystal).
- Rookie -> Ultimate: nothing in the pick (getRookieEvolutionTarget walks the list with no level check;
  calculateRequirementScore uses the minimum-stats rule for any non-Rookie target). Side effects come with level 5:
  +96 h lifetime, Tamer level award, evoTimer reset, no Vademon, over-levelled in Grades D and C (g12 from the
  proposal).
- Ultimate -> Ultimate (Infermon -> Diaboromon): tickConditions has no level-5 branch: one line (`level == 5 &&
  evoTimer >= N` -> getChampionEvolutionTarget). No level-5 type has targets today (retail or mod), so only Infermon
  would use it. Same level: evoTimer not reset (harmless); +96 h again at Diaboromon.
- Tsumemon -> Keramon at 24 h goes through getInTrainingEvolutionTarget: Keramon's row must score 3 (highest-stat flags
  on all six + from Tsumemon + care >= 0). **With today's empty row Tsumemon would stay In-Training forever** (care 1
  point, nothing else). Kuramon -> Tsumemon: one getFreshEvolutionTarget line (as Dodomon -> Dorimon).
- Hatch: REINCARNATE_BABY_TYPE[5] and the hatch stats -> Kuramon (g10_line_patch_sources.py); egg art unchanged.
- Tsumemon on an In-Training template (now Botamon's animations, 5 kg, Fresh tech): rebuild on Tsunomon (16, as
  Dorimon) [I: looks to be checked].
- Chart (chart_icons.py layout): the restaged tree overflows its 7 rows ("rows overflow for Keramon, Tsumemon,
  Kuramon", checked with the layout function on an edited copy of the tree in memory): every In-Training line gets its
  own Rookie rows. Fix: a one-Rookie line on a row with free Rookie slots (today's row 6 has Mushroomon, Kunemon and a
  free slot). Ultimates 20 of 21 cells; Champions back to 35 (5 columns would do).
- Tools: g4_design_doc.py flags level skips unless "skips_level" (Keramon -> Infermon, and Infermon -> Diaboromon
  repeats a level); evo_aim.py checks sources of level 3-4 only.
- Visions / city / test menu labels: types and tier texts as above; Kunemon's bed (handleSpecialEvolutions mode 2
  list) does not know Tsumemon.

**Kuramon's model [V, our code only: work/tools/glb_pose_views.py (new), dw1_species_rigid.py]**
- `kuramon.glb` copied to work/vendor/kuramon_glb/ (git-ignored: /work/vendor/ and *.glb). Sketchfab, LorisC93,
  CC-BY-4.0, "Kuramon" (sketchfab.com/3d-models/kuramon-bff4430b67d24f168f35bdcb8c8e681a), generator Sketchfab-16.12.0.
- 1030 textured triangles (595 vertices) + a 1030-triangle outline shell (MTR_line01, dropped); one skin of 21 joints
  (6 real: root, centre, chest, upper / lower eyelid, hip; the rest TP01 / CP01 / GP01 / FP01 points and leaves); one
  256 x 256 RGB PNG; 11 clips (s): ba01 1.67, ba02 2.29, bd01 1.25, bd02 1.42, bd03 1.88, bg01 1.25, bn01 2.50, br01
  1.33, bs01 1.58, bv01 3.75, fe01 2.92 (no fe02). Its own idle hovers 10-25 % of its height and blinks.
- Previews in work/out/kuramon_20261112/ (builder run with games/dw1 as the decomp root, not the shared work/dw1):
  on Botamon (1) full 1030 triangles MMD 52,644 B, height 94 (Botamon 107, Dodomon 117, Tsumemon 159), 2 palettes,
  texture error 4.94; decimated to 500: 33,260 B (ear bumps and one eye glint lost); on Poyomon (29): it floats
  124-165 units up. Facing as Tsumemon's (no --yaw). Not in species.json, g4_proposal.json or any build.
- Tool: species_floor_strip.py (new) renders a slot's frames at one scale with the floor, so hops and floating show.

### 30.100 Built: the Diaboromon line restaged on g11_test; WarGreymon's sitting sleep (2026-11-12) [agent]

The user's answers (2026-11-12): Kuramon from the secret egg; Kuramon -> Tsumemon at 6 h and Tsumemon -> Keramon at
24 h, fixed; Keramon -> Infermon as before; Infermon -> Diaboromon "checked once per day and only look for the stats to
4000/400 and be unhappy. Not timing connected"; Infermon an Ultimate with gains 4000 / 4000 / 400 / 500 / 400 / 400,
+96 h at both; Kuramon on Botamon, size 1.15, 1030 triangles; Tsumemon on Tsunomon; the city "yes, then 7 wins turns
rookies into keramon"; five visions "battletower 1, 3, 5, 7, 10"; Kunemon's bed no; Diaboromon in the Mega Cup yes.

**Data.** species.json: KURA appended (type 210; 181-209 keep their numbers), TSUM template 1 -> 16. g4_proposal.json:
Kuramon (Fresh, to Tsumemon, Bubble 0x71); Tsumemon In-Training (Battle, Bubble 0x76, gains_from 16); Keramon's Rookie
row = from Tsumemon, every stat may be the highest, care >= 0 (3 points for any Tsumemon; an empty row would have left
it In-Training for ever), "skips_level"; Infermon Ultimate, new gains, "skips_level"; Diaboromon's row: the four stats,
happiness "<0", "all", "daily" (no care / weight). Builds: TSUM 183 tall, 28,576 B; KURA 108 tall (Botamon 107),
52,644 B; V-pet sprites made for both (vpet_sprites.py make / apply).

**Code.**
- g10_line_patch_sources.py: REINCARNATE_BABY_TYPE[5] and the Botamon hatch stats -> Kuramon; getFreshEvolutionTarget
  Kuramon -> Tsumemon; requirement flag 0x40 (care and weight count as met: reqPoints = 2 before the stats); the daily
  check: tickConditions `else if (level == 5 && PARTNER_PARA.unused5 != PARTNER_PARA.age + 1)` -> unused5 = age + 1,
  getChampionEvolutionTarget (only Infermon has a level-5 target); unused5 = 0 in initializePartner and
  initializeReincarnatedPartner. unused5 is used by neither the decomp nor the mod, and saved (the whole PartnerPara).
- **The daily moment:** the first evolution check of each new in-game day = the first frame, after the partner's age
  (days lived) changed, in which retail would run a check (game time running, partner idle in the field, Tamer free,
  not the hour after waking). Normally just after midnight; if it sleeps through midnight, an hour after it wakes;
  on the day Infermon arrives, right after its evolution scene. Why: age changes at midnight and when a sleep passes
  it (clock.c, advanceToTime); retail's own conditions keep it out of battles, menus and sleep; the saved day stops a
  reload from checking twice. (Found on the way: retail checks run every game frame once a timer is due, not on the
  hour; NOTES §15 says "on the hour".)
- g4_patch_sources.py ("daily" -> flag 0x40), g4_evo_sim.py / evo_aim.py (0x40, level-5 sources; evo_aim prints
  "once a day, stats and bonus only"), g4_design_doc.py (care / weight "-", "checked once a day ..."); G4_DESIGN.md
  rerendered: 0 problems; aim Keramon -> Infermon 100 %, Infermon -> Diaboromon 100 %.
- chart_icons.py: a line with one Rookie shares an earlier line's row that has a free Rookie slot and free Fresh /
  In-Training cells: Kuramon | Tsumemon | Mushroomon, Keramon, Kunemon on row 6 (else 8 rows of 7); Infermon among
  the Ultimates (20 of 21 cells). Preview work/out/kuramon_20261112/chart_preview.png.
- g11_vision_patch_sources.py: + Tsumemon <- Kuramon, Kuramon <- egg 205. FCS01.dws: tiers 0 (none) / 1-2 / 3-4 / 5-6 /
  7-9 / 10, "to" types 210, 201, 202, 203, 204; seen triggers 780, 781, 782, 769 (new), 783 (still the Diaboromon
  vision's: the roof records test it, so the roof watcher now needs 10 wins); tier 0 ends the touch cells at once.
- g11_city_patch_sources.py (with KURA): Fresh -> Kuramon (790), In-Training -> Tsumemon (793), Rookie residents ->
  Keramon (796, new --rookie-triggers): types 3, 4, 17, 18, 31, 32, 45, 46, 57 and the story copies 128, 139, 140,
  151, 152, 163, 164, 176; the early-Tsunomon and Elecmon-at-4 lists empty. Keramon lacks slots 0x1C-0x1E that the
  Betamon / Kunemon / Penguinmon / Patamon / Biyomon NPCs have; the only File City script found playing one on a Rookie
  is the Item Shop clerk's pose (script 176, no wait): a missing slot leaves the idle on (startAnimation returns).
  market.dws: Tsunomon's corrupted lines from 793 (his 790 set dropped), Elecmon's lines and lights from 796.
- g12_megacup_patch_sources.py: Diaboromon (204) an entrant.
- Test menu: the Evolution page shows Infermon "Checked once a day, at any age"; Enter makes today's check due
  (unused5 = 0); the World page's Tower floors resets the five visions; labels Kuramon / Tsumemon / Keramon at 1/4/7.

**WarGreymon's sleep (the user's pick: "sit").** work/species/warg_sleep_sit.frames.json (copied from
work/out/warg_sleep_20261112/frames, the tool's name for it); species.json WARG slot_frames "0x09"; spliced into
work/out/species/WARG/WARG.MMD (species_slot_splice.py, base = donor = the live WARG.MMD): 122,286 -> 125,216 B, only
slot 0x09 differs (the 54 other slots and the TMD byte-identical); backup in kuramon_20261112/backup_*.

**Build.** g3_build g11_test (--evo-item-test --maps ... --text ... --egg-chance 100 --mega-cup-daily): exe 817,152 B,
all 239 MMDs and 208 texture slots read back, disc problems 0; native_build: 0 failed, imports KERNEL32 / msvcrt /
SDL3 / USER32. Rebuilt once more for the seen trigger 641 -> 769 (a test artefact made 641 look cleared: two --section
hooks in one run keep only the last; 641 was fine) and the exe once more for a menu label.

**Verified (hidden runs on copies of the g11_test card: Infermon, day 6; trimmed logs in kuramon_20261112/test_logs):**
- Secret egg: Numemon, lives 0 -> the near-black purple-striped egg in Jijimon's house, purple shards, Kuramon (210)
  hatches, happiness 50, lifetime 360, the naming prompt.
- Kuramon stays at timer 5, evolves at 6 -> Tsumemon; Tsumemon stays at 23, evolves at 24 -> Keramon (default stats).
- Keramon with Def 300 / MP 2000 / 60 kg / discipline 95 / 2 care mistakes: nothing at 71, Infermon at 72, lifetime
  +96 (235 -> 331); with discipline 50: nothing at 72 and 95, Numemon at 96.
- Infermon: stats met and unhappy after the day's check: no evolution for the rest of the day (06:00 -> 18:16); a new
  day (age changed) -> Diaboromon at once, lifetime +96; 50 care mistakes and 99 kg did not stop it. A new day with
  one condition missing (HP 3999, Off 399, Def 399, Brains 399, happiness 0): stays Infermon, each.
- Visions at 0 / 1 / 2 / 3 / 4 / 5 / 6 / 7 / 9 / 10 wins: none (rim text only) / 205 -> 210 (x2) / 210 -> 201 (x2) /
  201 -> 202 (x2) / 202 -> 203 (x2) / 203 -> 204; the real partner back after each; 769 set by the 7-win vision;
  "Look into the green light again?" with 769, "... purple light again?" with 783; F1 Tower floors 10 -> 6 clears
  782 / 769 / 783 and keeps 780 / 781.
- City at 0 / 1 / 4 / 7 wins (21:00; market 180, plaza 168, Jijimon's house 206): Botamon -> Kuramon from 1; the
  plaza's Tanemon -> Tsumemon from 4; the market's Elecmon and Kunemon -> Keramon from 7, not before.
- Chart in game (raised flags set): Kuramon, Tsumemon, Keramon on one row, Infermon and Diaboromon among the
  Ultimates (ingame_chart_g11_test.png). Kuramon in File City South (ingame_kuramon_field.png).
- WarGreymon (the user's 11-11 card, market, --partner 1300:3): 0x0B, then 0x09 plays its 51 frames and holds the last;
  yawn and stretch, down into the seat, feet where they were, no slide; after "Go to sleep" he stands (idle 0x00) in
  the fade-in (warg_sleep_sit_ingame_g11_test.png). The market's camera looks down from behind the Tamer, so the seat
  is foreshortened; "nothing under the floor" rests on the other agent's offline check.

**Not verified:** the Mega Cup with Diaboromon as the partner (code only); Kunemon's bed (unchanged); the daily check
across a real midnight or sleep (only through an age change); Rookie residents outside the market; a PS1 emulator;
g11_play (untouched).
**Open:** g3_build.py's items.lua (Redux helper) maps items as if the types were contiguous: it says 0x65 Kuramon, the
game's is 0x60 (Ice crystal). Rookie residents speak their retail lines as Keramon. Infermon (an Ultimate) now comes at
about 102 hours.

### 30.101 The roof at 9 wins again; Keramon residents only say "..."; Gabumon stays Gabumon (2026-11-12) [agent]

- **Roof (the user: "9 is fine"):** the four Diaboromon roof rows in file_city_south.json (crate / dog house, stand
  and reveal) lost their "also": [783] (the Diaboromon vision, at 10 wins since the restage): from 9 wins (798) again.
  Nothing else waited on a vision [V grep of work/maps, tools, native]: Jijimon away and Myotismon 797 (8 wins),
  Devimon in the big house, the purple tower and look 4 798 (9), WaruMonzaemon in the Rift Chamber and "Enter?" 799
  (10), night look 793, music / mist / Cherrymon 796, Soulmon 795 + 793. Test-menu labels back to "+ purple tower,
  roof scene" at 9 ("Jijimon away" added at 8). plaza.dws comment updated.
- **"..." (the user: "Keramon could just say '...'"):** g11_city_patch_sources.py dw12CityHush (map.c) and a hook in
  script_interp.c's SHOW_TEXTBOX: a plain TEXT box whose owner is an NPC of type Keramon on File City's screens with
  796 set is built from the script as before (so the script moves on), then rebuilt from DW12_CITY_HUSH ("..." in the
  game's text code). Only Rookie residents are Keramon there. SELECT lines and the shop code's own lines are not
  TEXT ops and stay: the Item Shop clerk (Patamon / Biyomon, screen 216) goes straight to the shop, which says its
  own "Take a look." / "Thanks." and works (bought a Sm. Recovery: 4800 -> 4700 Bits) [V]. Others by reading [I]: the
  plaza farm's Palmon gives the retail Meat after his "..." boxes; Penguinmon's curling asks its Yes / No after "...";
  the market Elecmon's "Where did the lights go?" lines are now "..." too (his lights stay out). **Changed
  2026-11-14** (the user: "Where did the lights go is fine"): dw12CityHush returns 0 for owner 0x0A on the market
  screens (180-203), so his two Keramon lines show again; the other Keramon residents still say "...". g11_test
  rebuilt (exe: map.c recompiled, no new warnings); checked in the generated map.c [V]; not seen in game (he is a
  random visitor; a forced --npc places him as Elecmon, not Keramon) [I].
- **Gabumon:** he was in the swap (type 139, the Treasure Hunt room 209, and 17): both taken out of ROOKIE.
- **Verified (g11_test rebuilt, hidden runs on copies of the g11_test card):** 8 wins: no Diaboromon on the plaza,
  767 clear; 9 wins: he stands on Jijimon's roof, the reveal plays (camera up, rear, breath, sway; 767 set), and a
  second entry from the market shows no second reveal; 7 wins: the market's Kunemon (Keramon) says "..." in every box,
  the Item Shop clerk (Keramon) runs the shop, the shop's Kuramon (Punimon) keeps its own line, Gabumon in room 209
  is type 139. Not tested in game: Elecmon, Palmon, Penguinmon, Betamon (not present on that card), Agumon (211).
- Screenshots: kuramon_20261112/ingame_roof_9wins.png, ingame_keramon_hush_market.png, ingame_keramon_shop_service.png.

### 30.102 The Library, phase 1: building drafts, the scripts generator, Gabumon's daily Champion (2026-11-13/14) [agent; in progress]

(Draft written early and updated as the work goes; see the end for what is built and tested.)

- **The user's decisions (via the coordinator):** librarian Gabumon; a new building in the meadow (File City South,
  all five crater looks), art from other areas; under construction when the meadow opens (WaruMonzaemon building
  the tower), finished with the tower, Gabumon outside first ("I'm working on a library! It's going to be amazing."),
  then inside; from his recruitment, wherever he stands, one Champion's requirements a day from a pool as big as the
  number of Digimon recruited; no "or use <item>" lines; the whole Diaboromon line (Kuramon, Tsumemon, Keramon,
  Infermon, Diaboromon) hidden from the library until Diaboromon is beaten (789), with every giveaway text;
  fragments later (one per area, one per arena tier, some at fun spots).
- **Building drafts (previews only, nothing in the game):** work/out/library_20261112/drafts/ (00_sheet.png, spots.png,
  A/B/C finished look 1 day + night, construction look 0, look 4, 2x close-ups; cells.json; the script
  work/tools/fcs_looks/library_drafts.py). A: the Grey Lord's Mansion's front cut from screen 35 (DGHA02); B: the
  Native Forest's hollow tree from screen 3 (MAYO04A); C: a 3D stone manor textured with screen 35's art, rendered
  through the meadow's camera (the tower's way). One spot for all: the top-left corner (the left side is inside look
  4's crater rim). Waiting for the user's pick.
- **Gabumon today [V]:** MAPHEAD 0xD1 places him (record 1, talk 6) in the Treasure Hunt room (209 ROOM14) once he
  has joined (217); talk 169:0x6 is flavour only ("Thanks for your business! / I just started to assist Drimogemon.
  I'm really good at looking for things."). His one effect, Drimogemon's better treasure tables, tests trigger 217
  (169 at 0x08A2 / 0x0B5C), not his presence: moving him breaks nothing. Mod: none (out of the 7-win Keramon swap,
  30.101). Joins in Misty Trees, mid-game.
- **Stages (onto the tower's 55 / 60 / 70, 30.56-30.62) [V conditions from market.dws / FCS01.dws]:** before 60
  (55 included: WaruMonzaemon at the fountain, the hedge still closed) Gabumon stays in room 209 once joined; **stage 1
  = 60-69** (the market's path open: prosperity >= 60 or 717 / 790; the meadow's look 0, the tower under construction,
  WaruMonzaemon by the ramp): the library under construction in look 0, Gabumon outside it; **stage 2 = FCS01's rule
  for 628** (prosperity >= 70 or 717 or 790; looks 1-4, the finished tower): the library finished, Gabumon inside.
  Conditions are tested directly (not 628, which only FCS01's head recomputes). Without Gabumon (217 clear) the
  building still stands and its shelves (press X) still work; nobody runs it.
- **Triggers [V grep of work/maps, tools, native, 2026-11-14]:** 634 Gabumon's library welcome said, 635 his first
  building-site line said; 636-639 and 641-649 kept for the fragments (later). 769 is the 4th vision's seen flag now.
  Unsaved scratch pstats 0xE4-0xEA (STORE_DATE into 0xE4-0xE7, the index 0xE8, the pool 0xE9, where he stands 0xEA).
- **work/tools/library_dws.py** (new, stdlib): from library_hints.py's data (item lines off; Lib.secret = the
  Diaboromon line: Kuramon, Tsumemon, Keramon, Infermon, Diaboromon) writes work/out/library_20261112/scripts/:
  LIBRARY.dws (the room: a g9 copy of screen 64; map head places Gabumon, record 0, talk 5, his room-209 NPC type
  0x8B, when 217 and the tower is finished; talk: a welcome once (634), today's Champion, "Want to look something
  up?"; 0x51 the shelves (press X); 0x52 the back door -> the meadow's arrival 0 until the building has a door; 0x61
  the shelf menu: "Fresh and In-Training | Rookie | Champion (A to K / L to Z) | More shelves" -> "Ultimate | Mega |
  Back"), one script per shelf (LIBFRESH, LIBROOKIE, LIBCHAMPA, LIBCHAMPB, LIBULT, LIBMEGA: 3 names + "More" a
  page, the last page "Back to the shelves", Triangle back; an entry shows the page when raised, else the hint, then
  the same page again; shelves with hidden members have two menu chains, `IF trigger(789)` picks), GABUDAY.dws,
  gabumon_room.dws (override of 209), registry.json, gated.txt, pool.txt. Sizes (assembled): shelves 3.9-11.8 KB,
  LIBRARY 0.9 KB, GABUDAY 12.4 KB (limit 16 KB). The whole registry with these rows went through g9_maps.py into the
  scratchpad: screen 244 LIBRARY (script 227), 209's override, all scripts assembled, 0 problems.
- **Gabumon's daily Champion (GABUDAY) [V ops in the decomp]:** the pool = the first N of pool.txt, N = Digimon
  recruited (the 50 RECRUITS join triggers counted, as devmenu_game.c lists them), at most 35; the day: STORE_DATE
  (op 0x25) into 0xE4: index = (year x 30 + day) mod N, reduced as it goes (ADD_TO_PSTAT saturates at 255; simple ops
  run in the same frame: their handlers longjmp back to the loop), so it is the same all day and moves on at
  midnight. Order: the Champions of the Rookies met first: the starters Agumon and Gabumon, then the eggs' lines in
  the rebirth box's order (REINCARNATE_BABY_TYPE: Punimon -> Tsunomon, Poyomon -> Tokomon, Yuramon -> Tanemon; the
  mod's Rookies after the retail ones), Kunemon, the fifth egg (Dorimon); the code-only Nanimon, Numemon, Sukamon last.
  Each line: "Today's digivolution: X!", where it grows from, what it wants (stats, weight, care). No line names the
  hidden line (checked by the generator).
- **Room 209:** Gabumon stays there until the meadow opens (head: `IF prosperity >= 60 or 717 or 790` skips him);
  his retail lines stay, today's Champion follows them. Nothing else to move: the Treasure Hunt is Drimogemon's.
- **Kept back until 789 (the user: the whole line, every giveaway) [V generator check + runs]:** Kuramon (Fresh shelf:
  its menu line, page, hint; the page holds the secret egg), Tsumemon (In-Training shelf), Keramon (Rookie shelf),
  Infermon (Ultimate shelf), Diaboromon (Mega shelf). The four shelves have a second menu chain behind `IF
  trigger(789)`. Checked for giveaways: no other page, hint or daily line names any of the five (the generator fails
  on one); the eggs' pages say only "Hatches from one of Jijimon's eggs" (Dodomon: the rare violet egg); Numemon's
  page says only "A Rookie that fits nothing else after 4 days turns into Numemon" (not the Keramon case); no page
  lists "grows into" targets, only sources; Infermon (now an Ultimate) is not in the daily pool, and no Champion
  grows from the line. After 789 they show like the others (the hint until raised).
- **Built: g11_test (2026-11-14)** with the generator's rows merged into work/maps/file_city_south.json (backup:
  work/out/library_20261112/backup_20261114/; additions only, CRLF kept): screen 244 LIBRARY (script 227: every
  override's script id moves up by one), override 209 (script 270), scripts LIBFRESH..LIBMEGA, GABUDAY. g3_build
  g11_test (--evo-item-test --maps --text --egg-chance 100 --mega-cup-daily): problems 0; native_build: 0 failed,
  imports KERNEL32 / msvcrt / SDL3 / USER32. Logs: work/out/library_20261112/g3_build_g11_test.log,
  native_build_g11_test.log. Nothing in File City South changed (the building waits for the user's pick); until then
  the library is reached by F1's warp list (screen 244) and its back door leads to the meadow's arrival 0.
- **Runs [V, hidden, copies of the g11_test card, day 6; sheets work/out/library_20261112/tests/]:**
  - room 209 at 40 prosperity (217 set, 717 / 790 cleared): Gabumon there; his retail lines, then "Today's
    digivolution: Drimogemon! / Drimogemon grows from Gabumon, Patamon or Gazimon. / It wants good Offense, a sturdy
    body and a few care mistakes." (index 6 = day 6, pool 7th); the clock set back across midnight (day 7): Ogremon,
    the 8th (room209.png, room209_next.png).
  - room 209 at 75: only Drimogemon (Gabumon has moved on).
  - the library at 75: Gabumon placed; the welcome, today's Champion, "Want to look something up?", the shelf menu,
    Champion -> A to K -> "Airdramon | Angemon | Apemon | More", Airdramon's hint (not raised on this card), back on
    the same page (lib.png).
  - Mega shelf (raised flag 571 set for Phoenixmon): without 789 "H-Kabuterimon | Phoenixmon | SaberLeomon | More"
    and Phoenixmon's full page (4 boxes); with 789 "Diaboromon | H-Kabuterimon | Phoenixmon | More", Diaboromon's
    hint (mega_both.png).
  - the back door (0x52): to screen 239.
- **Not done (waits for the building pick):** the construction / finished art in the five looks, the door step-on and
  arrival in File City South, Gabumon outside at 60-69 (draft: scripts/meadow_gabumon_DRAFT.dws: FCS record 2, talk
  7, his "I'm working on a library!" line, then today's Champion), LIBDOOR (the library's way out) to the new
  arrival, F1 rows. Not run: the shelves' other pages one by one (the generator checks every line's width and every
  script's size), a 50-recruit pool, years > 0, PS1.

### 30.103 The Library, phase 2: a bigger manor (C+ / C++), only with Gabumon (2026-11-14) [agent; drafts only, no build]


- **The user (2026-11-14):** building C ("I like C the most, but the building looks a bit small and the door would be a
  bit goofy small"): bigger, a proper entrance; two sizes to choose from. New rule: "only library if recruit gabumon":
  without Gabumon (trigger 217) the meadow stays as it was in every look (no scaffold, no building, no door); once he
  joins, the library appears at the city's stage (60-69 construction + him outside; 70 / 717 / 790 finished + him
  inside).
- **How the meadow's looks are picked [V g9_patch_sources.py map_variants, file_city_south.json]:** screen 239's
  registry row has four variants {trigger, file, recipe}: 798 FCSOUTH4, 796 FCSOUTH3, 793 FCSOUTH2, 628 FCSOUTH1, else
  the base FCSOUTH (look 0). map.c's dw12PickMapFile takes the first row whose one trigger is set and keeps that file
  for the background re-reads. Each look is one .MAP (10,548 B: collision, exits, NPC records) and one .TFS (329,304 B:
  the picture, three palettes) in DW12MAP.BIN; the building is baked into the .TFS, its door cells into the .MAP.
- **Switching the library off without Gabumon: options**
  1. *A library copy of every look, picked by derived triggers (no code change):* five more files (FCSOUTHL,
     FCSOUTH1L-4L, made by make.py with the library drawn in, construction in look 0, finished in 1-4; their .MAP
     with the door cells and the arrival): +5 x 339,852 B = +1.7 MB in DW12MAP.BIN, no RAM. The picker takes one
     trigger a row, so the head computes "look n and Gabumon" into four triggers before SET_SCRIPT (as it does 628),
     rows in order: 1L-4L each before its plain look, then FCSOUTHL on 217 itself, then the plain base. Cost: four
     of the free triggers (636-639), ~25 head lines, make.py's library pass. Without 217 every look is exactly
     today's file.
  2. *The same files, the picker given a second trigger per row* ("also": 217; g9_patch_sources.py's table and loop
     plus g9_maps.py's variant field, ~10 lines in shared build tools): no derived triggers, no head lines.
  3. *An overlay (map objects or a G11-details-style sprite layer) shown only with 217:* no new pictures, but File City
     South has no map images today and the details layer already uses its free VRAM page (640: puddles, pulses, mist),
     the building (~230 x 150 px) would need its own CLUT rows for day / dusk / night, its depth against characters,
     and HD tiles of its own; collision would still differ (door cells), so it needs a second .MAP or scripted cells.
     The most work and the most risk.
  4. *Bake it in always and only hide the door:* breaks the rule ("nothing" without Gabumon).
  **Recommended: 1** (2 if the four triggers are wanted for the fragments). [V file sizes from g11_test's
  g9_manifest; I the head lines and make.py pass, not written yet]
- **Script side for the rule (written, not wired; work/tools/library_dws.py -> scripts/meadow_gabumon_DRAFT.dws):**
  FCS01's head, right after 628 and before SET_SCRIPT: clear 636-639, then with 217 set 636 = 628, 637 = 793,
  638 = 796, 639 = 798 (option 1); the registry's variant rows in order FCSOUTH4L 639, FCSOUTH4 798, FCSOUTH3L 638,
  FCSOUTH3 796, FCSOUTH2L 637, FCSOUTH2 793, FCSOUTH1L 636, FCSOUTH1 628, FCSOUTHL 217, else FCSOUTH. After SET_SCRIPT:
  Gabumon (record 2, talk 7, NPC type 0x8B) placed when 217 and 60-69 (the meadow open, the tower not finished).
  Section 7 his site lines ("I'm working on a library! It's going to be amazing.", once more the first time, 635),
  then today's Champion (GABUDAY, caller 2). Section 54 the library's door (step-on, only in the L looks' cells):
  finished -> WARP_TO 244 exit 0; look 0 -> "It isn't finished yet." and a step back (as the tower's 53). The
  library's back door (LIBRARY 0x52) will go to a new meadow arrival in front of the door (exit 4: exits 4-9 unused),
  facing out (rotation 3812: the front looks down-right, turned 25 degrees). Room 209 and the library room are as
  built (both already need 217). Triggers then: 634 / 635 as before, 636-639 the derived looks (option 1), 641-649
  left for the fragments.
- **Drafts (work/out/library_20261112/drafts2/, 6.6 MB; work/tools/fcs_looks/library_drafts2.py, new, reuses
  library_drafts.py unchanged) [V by looking at every picture]:** 00_sheet.png (per size: finished look 1 day,
  construction look 0 day, finished look 1 night, finished look 4 day), Cp_* / Cpp_* (the four pictures each, 640 x
  512) and Cp_closeup_2x.png / Cpp_closeup_2x.png (finished | construction, 2x, with scale boxes at the steps: the
  Tamer 300, a Champion 430, WarGreymon 622), spots.png (blocked red, door step-on yellow, approach green per size;
  look 4 with both), cells.json. The building is rendered once per stage and laid over each look (its shadow, glow,
  the look's grade; night as round 1 did it).
  - **C+:** 2,100 x 1,150 (round 1: 1,500 x 900), two storeys of 560 (eaves 1,210), six window bays a floor, string
    course, cornice, two chimneys; an arched double door 460 x 600 on a 90 plinth (two leaves, a mullion, a lit
    fanlight, stone jambs and voussoirs) inside a portico 1,100 wide (four columns 900 high, entablature, pediment),
    five steps. Door at world (-1,669, 1,877), picture (169, 126); 8 door cells, 771 blocked.
  - **C++:** 2,700 x 1,350, three storeys of 520 (eaves 1,650: the top floor and the roof run out of the picture, as
    the tower does), eight bays; door 520 x 680 in a 1,260 portico of 1,080 columns. Door (-1,877, 1,800), picture
    (149, 130); 11 door cells, 950 blocked. Its left end runs past the picture's left edge.
  - Both [V computed]: no cell on the tower, look 4's crater (blocked, rim, ring), any trigger cell of look 1, an
    arrival or Jijimon's spot; nearest cells: arrival 0 (the path in) 6.7 / 5.0 cells, Jijimon's spot 7.2 / 7.8, the
    red disc (manhole) 4.5 / 3.0. Scale: the door is 2x the Tamer and 1.4-1.6x a Champion (the tower's door: 330 high).
  - Not done: fitting to the meadow's 256 colours (later, by make.py's fit), HD tiles, the construction look's walls
    are generic rubble (the scaffold covers the front).

### 30.104 The look picker learns a second trigger per row (option 2); the library's look rows drafted (2026-11-14) [agent]


- **Why:** the library exists only with Gabumon (217); its pictures are separate look files picked before the plain
  ones, and the picker took one trigger a row. Option 2 (the coordinator's call, to keep 636-639 for the fragments):
  a row may name a second trigger that must be set too.
- **The change [V diff against the backups in work/out/library_20261112/regress_before/]:** g9_maps.py passes a
  screen variant's optional "also" into the manifest (and prints it); g9_patch_sources.py map_variants gives the
  DW12_MAP_VARIANTS table an `also` field and dw12PickMapFile the test `isTriggerSet(trigger) && (also == 0 ||
  isTriggerSet(also))`, **only when some row has one**: without, it writes exactly the code it wrote before. Checked
  by running the old and the new map_variants on g11_test's and g11_play's manifests (38 rows each, none with
  "also"; g11_play's read only): identical output; with "also": 217 on one row: the field, the row `{ 239, 628, 217,
  "FCSOUTH1" }` and the two-trigger test. No registry in work/maps has a variant with "also" (npc_overlays' "also"
  is another feature). Both files keep their CRLF line ends.
- **Library rows (draft) [library_dws.py variant_rows(); scripts/fcs_variants_DRAFT.json, meadow_gabumon_DRAFT.dws]:**
  FCSOUTH4L (798 + 217), FCSOUTH4 (798), FCSOUTH3L (796 + 217), FCSOUTH3 (796), FCSOUTH2L (793 + 217), FCSOUTH2
  (793), FCSOUTH1L (628 + 217), FCSOUTH1 (628), FCSOUTHL (217: look 0 with the library under construction), else
  the screen's own FCSOUTH. No derived triggers and no head lines: 636-639 stay free for the fragments.
- **Regression (g11_test rebuilt with the change, no library rows; logs work/out/library_20261112/
  g3_build_g11_test_regress.log, native_build_g11_test_regress.log) [V]:** disc problems 0; the generated source diff
  work/patches/g11_test.diff byte-identical to the copy taken before; g9_manifest.json identical; DW12MAP.BIN and every
  per-screen file the G9 step wrote (FCSOUTH, FCSOUTH1-4, TRISHOP, BTOWER*, CHAMBER*, DATAARENA, LIBRARY: .MAP / .TFS
  and their dw1_map folders) and the PS1 ELF have the same SHA-1 as before; native_build recompiled 0 of 154 files
  (no source changed), imports KERNEL32 / msvcrt / SDL3 / USER32. Two hashes moved, both from dates: dw1.exe (the PE
  header's link time, 2026-11-14 18:09:44, is new at every link) and g11_test.bin (its directory records carry the
  files' modification times, e.g. ALLTIMX.TIM / DW12.BIN 2026-11-14 17:06) [I that nothing else differs in the image:
  the old image itself was not kept, only its hash].
- **g11_play [V, read only]:** its manifest's 38 variant rows have no "also", and the old and new map_variants write
  the same code for them, so a g11_play build from today's inputs gets the same picker code. Note (not from this
  change): work/maps/file_city_south.json has carried the library's rows since phase 1 (screen 244, room 209's
  override, the shelf scripts, GABUDAY), so a g11_play rebuild now would include them.

### 30.105 The library built into the meadow (C+); trees in front of the library and the tower (2026-11-14) [agent]


- **The user (2026-11-14):** C+ ("C+ is fine but there is some issues with the background trees looking unnatural
  when they should be a bit infront on the library. Same issue for the battletower I guess."). The coordinator: the
  nearer border foliage composited back over both buildings with leafy edges (a foliage mask of the original picture,
  only clumps whose base is nearer the camera than the building there), the tower's cables and spikes behind the
  nearer trees, the HD versions too; then wire the library: its look copies on the "also" rows, the door, the way
  out, Gabumon outside at 60-69, "It isn't finished yet." at look 0, F1 rows; g11_test and hidden runs.
- **Trees in front [V code; pictures below]: work/tools/fcs_looks/foliage.py (new).** The border foliage = palette 0's
  "trees" colours (map_kitbash.colour_class) of the base picture in clumps touching the picture's edge or of 2,500+
  pixels. Kept in front of a building: the foliage its lower edge cuts (trees continuing below it are nearer the
  camera) grown back up into it along the leaves for at most ~34 pixels (a per-column reach varied by smooth noise, so
  the tops are bumpy like crowns), only where leaves ~800 units up their pixel's ray (also varied) would be nearer than
  the building's surface there (its fragments' camera depth, C.Frag), never on thin parts (cables, rails, poles: no
  dotted lines) and not as crumbs under 20 pixels; a half-pixel soft edge. The first try (every covered foliage pixel
  nearer than the building) put the replaced tree clump back over the library's lower walls: the building stands
  where that clump was, so only foliage continuing below its lower edge counts.
  - tower.py add(): the picture with the tower's shadow kept as `ground`; after the tower is composited, the foliage
    alpha puts `ground` back, its glow is cut there, `changed` (what the palette fit refits) is the visible tower
    only. library.py (new): the same for the manor (library_drafts2.py's C+ geometry and materials), plus its cells:
    blocked (footprint + hidden ground), the door (step-on 54) and arrival 4 (330 out from the foot of the steps,
    facing out: rotation 3812).
  - make.py: "1L"-style arguments; a recipe with "library": true draws the library after the tower (finished from
    stage 1, the site in stage 0), blocks its cells, sets 54 on its door cells, keeps the crater's rim / ring clear
    around its door and arrival, and writes arrival 4 and the "54" cells into look.json (map_kitbash.apply_art already
    applies any "cells" / "arrivals"). New recipes work/maps/fc_south_look0L.json-4L.json -> work/out/fcs_looks/look0L-4L.
- **Wiring (backups of every changed file: work/out/library_20261112/backup_20261114c/, with the old look art):**
  - work/maps/file_city_south.json: screen 239's variants in the order FCSOUTH4L (798 + also 217), FCSOUTH4 (798),
    FCSOUTH3L, FCSOUTH3, FCSOUTH2L, FCSOUTH2, FCSOUTH1L (628 + 217), FCSOUTH1 (628), FCSOUTHL (217), else FCSOUTH
    (library_dws.variant_rows(); the picker's "also", 30.104).
  - work/maps/fc_south.json: NPC record 2 = a copy of room 209's Gabumon (record 1, type 0x8B) at (-890, 1744),
    rotation 3812, talk 7 (in front-right of the library's steps, clear of the scaffold).
  - work/maps/FCS01.dws: the head places Gabumon (record 2) with 217 at 60-69 (not 70+ / 717 / 790); section 7 his
    site lines ("I'm working on a library! It's going to be amazing." always; "Every book in it will be about
    digivolution. Until it opens, ask me anything!" the first time, 635), then today's Champion (GABUDAY, caller 2);
    section 54 the library's door: 70+ / 717 / 790 -> WARP_TO 244 exit 0; else "It isn't finished yet." (the Tamer)
    and a walk back to arrival 4's cell (-1550, 1550).
  - LIBRARY.dws (library_dws.py LIBDOOR = 4): the back door (0x52) -> 239 exit 4.
  - native/host/devmenu.c: World row 10 "Gabumon joined yes / no (trigger 217: the library)": toggles 217; on, it
    clears 634 / 635 so his first lines replay; the message says which stage shows.
  - work/tools/fcs_looks/hd_looks.py: "1L"-style looks (the library drawn as make.py does), NAMES for FCSOUTHL /
    FCSOUTH1L-4L.
- **Made [V]:** make.py 0 1 2 3 4 0L-4L (~27 min, logs work/out/library_20261112/make_looks.log): the plain looks'
  blocked / rim / ring / door cells and arrivals identical to before (look.json compared with the backups): the
  walkable meadow did not change; the library looks: +88 (look 0L) / +80 blocked cells, 8 door cells (54), arrival 4
  (-1530, 1578, rotation 3812), the crater's rim / ring unchanged; 245-255 colours a look. Before / after at 2x:
  work/out/library_20261112/trees/library_before_after_2x.png and tower_before_after_2x.png (looks 1 day, 0, 4 day,
  1 night; "before" for the library = drafts2's C+, for the tower = the previous looks): the left border bushes now
  stand over the library's lower-left corner, side and the base left and right of the portico (bumpy tops, leafy
  edges), the construction site's scaffold foot likewise; the right tree line over the tower's plinth end and lower
  right side; the cables, spikes, crane legs and scaffold poles stay whole in front.
- **Feedback on the first pass (the coordinator, 4x):** foliage had landed on the entrance (a dark shrub over the left
  steps and the landing, small bushes between the right-hand columns), and the edge along the tower plinth's right
  side ran as an even ~3 px staircase. Fixes: library.py entrance_zone (the portico, landing and five steps, also the
  site's future steps, as a picture mask: the projected box 180 units wider and deeper than the steps, up to the
  pediment, dilated 4 px) where foliage never goes; foliage.py: a 2D noise (6-px clumps, +-350 units) on the depth
  test, and a ragged edge towards the visible building (within 6 px of it a pixel stays only where fine noise and the
  leaf's own brightness beat a falling threshold; no single-pixel spikes). The first HD merge (200 tiles of the first
  pass) was undone by restoring the pack's index (work/out/hd/pack_index_backup_20261114.txt) before the remake.
- **Remade [V]:** make.py 0-4 / 0L-4L again (make_looks2.log): the plain looks' cells and arrivals still identical to
  the backups; the L looks as before (+80 / +88 blocked, 8 door cells, arrival 4). Checked at 4x on the fitted pictures
  (looks 1L / 4L / 0L, 1 / 4): the portico, landing, steps and columns carry no foliage; the bushes stand at the
  library's left corner, left side and the site's scaffold foot; the tower plinth's right edge breaks into leafy clumps
  (no even steps). Sheets refreshed: work/out/library_20261112/trees/library_before_after_2x.png,
  tower_before_after_2x.png.
- **Built: g11_test (2026-11-14, the second build of the day with the fixed looks):** g3_build (--evo-item-test --maps
  --text --egg-chance 100 --mega-cup-daily): problems 0, the five library variants listed with "trigger N and 217";
  work/patches/g11_test.diff carries the picker's `also` field and test; native_build: 0 failed, 0 warnings (the
  first build of the day: 1 warning, not shown by the tool), imports KERNEL32 / msvcrt / SDL3 / USER32. Logs:
  work/out/library_20261112/g3_build_g11_test_library2.log, native_build_g11_test_library2.log.
- **Hidden runs [V, copies of the g11_test card; screenshots work/out/library_20261112/tests_phase3/]:**
  (a) without Gabumon (217 cleared): at 75 the plain look 1 (trees in the top-left corner, no building), at 65 the
  plain look 0 with WaruMonzaemon only, no Gabumon record placed (a_no_gabumon_75_65.png); (b) 217 at 65: look 0L,
  the scaffolded site, Gabumon (type 139, (-890, 1744)) outside; talking: "I'm working on a library! It's going to be
  amazing.", the first time "Every book in it will be about digivolution. Until it opens, ask me anything!", then
  "Today's digivolution: Drimogemon! / Drimogemon grows from Gabumon, Patamon or Gazimon. / It wants good Offense, a
  sturdy body and a few care mistakes." (b_site_gabumon_lines.png); walking onto the door from arrival 4: "It isn't
  finished yet." and the step back (b_door_not_finished.png); (c) 217 at 75 + 717: look 1L, the finished library,
  its door -> screen 244 at (-600, 500) with Gabumon inside; the back door (press X, 82) -> 239 at arrival 4
  (-1530, 1578), rotation 3812 (c_in_and_out.png); (d) the tower in game with the bushes over its plinth's end, and
  look 4L (798 + 217) with the library in the charred meadow (d_tower_and_look4L.png); after the fixes once more:
  final_ingame.png (the plain meadow, the site with Gabumon, the finished library's clean entrance, inside, the tower).
- **HD [V packed and merged; not looked at in game]:** hd_looks.py prep (the library drawn as make.py does) -> the GPU
  upscale (RealESRGAN_x4plus, tile 128 / pad 16) -> the game's 1x pictures of the ten look files from g11_test's G9
  container (a scratch driver around hd_tiles.extract_map: added files are not on the retail disc) -> compose -> pack
  (20 tiles a look) -> merged into work/out/hd/pack: 200 new tiles (index 15,082 -> 15,282 lines; backup
  work/out/hd/pack_index_backup_20261114.txt; the first pass's merge was undone by restoring it first). Work folder
  work/out/hd/fcs_hd_20261114 (composed, extract, pack; the upscale's input / output pruned).
- **Not done / open:** the HD pictures in game (DW1_HD_DEBUG run); dusk not looked at (its palette is fitted as the
  others); PS1 untested; g11_play not rebuilt (it would take every library change above with it).

### 30.106 The library room of its own, Gabumon at a librarian's desk (2026-11-14) [agent]

- **The user (2026-11-14):** "modify the inside of the library to be unique, but still based on the current one. Also,
  Figure out a better place for Gabumon, not just middle of the room." The coordinator's design: keep screen 64's
  shape, shelves, back door and camera; 3D props drawn through the room's own camera, palette-fitted, collision
  updated; a librarian's desk in the middle, a little toward the back, Gabumon behind it (fixed), a big round rug;
  a few props that read at 320 x 240; two layout variants first; HD tiles as for the meadow.
- The test pictures made before the entrance fix moved to work/out/library_20261112/tests_phase3/old_before_fix/
  (a_no_gabumon_75_65, b_site_gabumon_lines, b_door_not_finished, c_in_and_out, d_tower_and_look4L); final_ingame.png
  is after the fix.
- **The room: work/tools/fcs_looks/library_room.py (new) [V].** Reads screen 64 YAKA24 decoded by dw1_map.py
  (work/out/library_room/s64) and draws the props through its own camera (common.camera, the meadow's Frag renderer,
  crater.light with a light from above the camera), with contact shadows under them, warm pools under the lamps, and the
  wallpaper tinted green (see the wall tint below). The picture is fitted to one 256-colour palette (fit.py with the one palette as
  day, dusk and night: the room is indoors). Props: the librarian's desk (wood, a brass-shaded lamp, a ledger, book
  stacks, a bell), a round deep-red rug with a gold border under it, a reading table with two chairs, a book and two
  candles (front left), a rolling ladder on the left shelves, a globe on a stand and a potted plant (front right), a
  second plant at the back left, a framed evolution chart (boxes joined by lines) on the back wall.
- **Two layouts, the sheet work/out/library_20261112/room/layouts_2x.png [V]** (2x, red = blocked, green = the shelves'
  press-X, outlines = Gabumon 260 high and the Tamer 300 high where they talk):
  - A: the desk across the room facing the camera, on the rug's centre (x -280, z -250, 720 long), Gabumon at its
    open right end (x -320, z 255, rotation 3072: facing the camera; he now turns to watch the Tamer, below).
  - B: the desk end-on (along x) in the middle, Gabumon behind it with a one-cell talk slot through the desk.
  - **Picked A.** The desk reads as a counter from this camera (B's reads as a narrow bench); the backgrounds have no
    depth, so a character always draws over the picture unless a map object covers him: Gabumon standing behind a
    desk would be drawn in front of it. At the open end he stands beside it, never over it, and nothing lies between
    him and the Tamer, so a plain walk-up talks (the game's talk needs the two to touch, after the wall test: B's
    desk needs a talk slot cut through it). He also stands close to where the Tamer comes in (the back door's arrival
    x -600, z 500), facing the room.
- **Collision [V]:** the props' footprints and every walkable cell whose centre a prop hides (the "upright" parts:
  the rug does not count) are blocked, and Gabumon's own cell. The shelves' press-X (0x51) moves from screen 64's
  floor cells (the hidden trap book) to the two rows of walkable cells along the left and right shelves (51 cells;
  see the shelf fix below); the back door's 0x52 cells stay. Walkable cells 531 -> 442 (shelf cells 35 -> 51). Of the room's five map objects, two stay
  (the door frame, the front book piles); the floor hatch, the trap book and one our props cover are dropped.
- **The kept map objects copy the background [V].** Screen 64's door object (144 x 120 at 368, 120) is the
  background round the back door with the doorway as 0x8000 texels (black with the semi-transparency bit, so what is
  behind shows); the front book piles' object the same. With the wall turned green they would have drawn the old
  beige wall back over it, so library_room.match_objects redraws their texels from the new picture (CLUT 17 / VRAM row
  485 rebuilt: 0x8000 kept, 114 colours from the picture); composited over the background they differ from it in 0
  pixels. gpu_hd.c's overlay_cutout compares colours, so in HD the tile under them is drawn.
- **Wall tint [V, by eye at 2x]:** screen 64's wallpaper has saturation 0.34-0.40 (median), so the first
  per-pixel test (< 0.38) left the door wall and the right wall beige or blotchy. Now: on a lightly blurred copy,
  wallpaper-coloured (saturation 0.18-0.5, hue 22-55) large areas above the shelves' tops, and on the back door's wall
  down to the chairs; the three wooden pillars, the shelves below their tops (lines read off screen 64), the door
  frame, the doorway, the chairs and the lamp are left out. The final picture:
  work/out/library_room/LIBRARY/day.png (214 colours, mean fit error 0.61, after the slot-0 fix below).
- **Paths, static [V]:** a 4-neighbour flood fill over the room's non-blocked cells from the back door's arrival cell
  (44, 44) reaches all 442 walkable cells (376 floor, 51 shelf press-X, 15 door); over the cells the Tamer's centre
  can be in (walkable, no blocked 4-neighbour: 289 cells) it reaches all 289, among them 8 shelf and 10 door cells; 21 reachable cells lie within
  touching distance of Gabumon's spot (the nearest 70 units). The space behind the desk (between it and the back-left
  shelves) is blocked: the desk, the ladder and the plant hide those cells from the camera.
- **Slot 0 [V]:** fit.py keeps palette slot 0 see-through (0x0000) for the base's slot-0 pixels, as on the meadow;
  screen 64's slot 0 is a colour (0x0C84, dark brown: 127 pixels in the chairs' backs and the like), so the first
  fit left those pixels see-through (black in game; in HD, with DW1_HD_DEBUG, the door object's texels over them showed
  as magenta "not the tile's art" dots). library_room.py now keeps no pixel see-through when the base's slot 0 is a
  colour: 0 slot-0 pixels, 214 colours, mean error 0.61.
- **Gabumon watches the Tamer (the user, 2026-11-14: "still see gabumon in the middle, not even looking at the
  player"; that was the phase-3 room) [V code, overworld.c]:** his record's follow mode 2 with tracking_range 1600
  (registry "set"; library_dws.py's fragment the same): overworld.c's case 2 turns him towards the Tamer (0x71 per
  frame) while the Tamer is inside the square +-1600 round his place (NPCEntityIsInTrackingRect: x -1920..1280,
  z -1345..1855, nearly the whole room), idle animation, no walking; outside it he goes back to his waypoint AI (his
  one waypoint is his own place). The retail record from room 209 had follow mode 1, range 0. He also turns to the
  Tamer when talked to (seen in the first run: rotation 3072 -> 1485).
- **Shelf press-X fix [V].** The first hidden run's seek to a shelf cell stopped at z 968, short of the 0x51 row
  (z 1000-1100), and nothing happened: tamer.c's checkMapInteraction reads the value under the Tamer's centre
  (getTileTrigger), and map_collision.c keeps his centre a radius (DIGIMON_DATA radius, 100 or more) from any blocked
  cell, so a row right against the shelves can never be stood on (retail's door cells are three columns deep for the
  same reason; only the inner two can be stood on). The press-X cells are now the two rows along each shelf wall:
  z 900 .. 1100 (x > -300) on the right, z -1400 .. -1200 on the left; 51 cells. The picture is unchanged (same
  background.png bytes), so the HD tiles stay.
- **Wiring [V].** Registry (work/maps/file_city_south.json) screen 244: "copy": 64 with its "exits" / "entry" rows
  replaced by "map": "work/out/library_room/LIBRARY" (the folder carries exit 0 -> 239 exit 4, as LIBRARY.dws's
  WARP_TO does, and entry npcs on); Gabumon's npc spec: pos (-320, 255), rotation 3072, set script 5, follow_mode 2,
  tracking_range 1600. The coordinator's screen-243 "coll_cells" block (23:07) kept. library_dws.py: its registry
  fragment the same, LIBRARY.dws's header comments (the scripts' code is byte-identical). Interaction spots: talk 5
  unchanged; 0x51 / 0x52 as above. Backups: work/out/library_20261112/backup_20261114_room/ (file_city_south.json,
  library_dws.py, hd_pack_index.txt).
- **Built [V]:** g11_test (g3_build --evo-item-test --maps --text --egg-chance 100 --mega-cup-daily; log
  work/out/library_20261112/g3_build_g11_test_room.log): problems 0, "screen 244: LIBRARY (208898 + 393832 B)";
  native_build (native_build_g11_test_room.log): 0 failed, 0 warnings. Final build at 23:20 (disc 23:17-23:20, exe
  23:20:44), carrying the coordinator's screen-243 registry block and DATAARENA.dws as it was on disk at 23:17.
- **HD [V]:** the built container's LIBRARY picture (hd_tiles extract via a driver for added files: screen 244 ->
  MAP17_LIBRARY) equals day.png pixel for pixel; RealESRGAN_x4plus (wsl_upscale.sh, cuda, tile 128 / pad 16), grain
  0.7 / restore 1.5, hd_tiles pack (24 tiles), merged into work/out/hd/pack (index 15282 -> 15306 lines, folder
  MAP17_LIBRARY). Work folder work/out/hd/library_hd_20261114 (extract, x4_grain, pack). The shelf fix afterwards left
  the tiles' hashes unchanged (checked against the final build). The kept door / book-pile objects have no HD pieces of
  their own; they match the background, so gpu_hd.c's cut-out draws the tile's HD art under them. In game at 2x
  (--hd 2, the pack): the room's tiles drawn from the pack, no load failures.
- **Hidden runs on copies of the g11_test card (final build) [V]:**
  - Meadow -> library: 217 + 717, prosperity 75, warp 239:4, seek the door (54): screen 244 at the back door's
    arrival (-600, 500), the "Library" name card; Gabumon already turned to the arrival (rotation 1494).
  - Walk to the desk and talk (634 cleared): the seek stops at (-565, 464), 322 from him, and talks: "Welcome to the
    library! It's finally finished!", "Every book here is about digivolution...", "Today's digivolution:
    Drimogemon!", its line, its needs, "Want to look something up?", Read the shelves / Not now -> the shelf menu ->
    Fresh and In-Training -> Botamon / Dodomon / Poyomon / More -> Dodomon's page; Triangle closes the menu (the
    game's cancel: SELECT goes on after itself, END_SECTION).
  - Gabumon watching: the Tamer walked down, left, up and right round the room; Gabumon's rotation followed him at
    every step and matches the bearing to the Tamer exactly (e.g. Tamer at (-600, 500) -> 1494, at (750, 487) ->
    2932, at (713, -463) -> 3468); 2x shot with the Tamer off to his right and Gabumon turned to him.
  - Shelves: from the arrival the seek reaches the right shelves' press-X at (-282, 918): "Shelves full of
    books|about digivolution." then the shelf menu; Triangle out. From the room's middle the left shelves' row at
    (-52, -1231): the same.
  - Back door: seek 0x52 -> screen 239 at (-1530, 1578), rotation 3812 (the library door's arrival 4).
  - Paths: the walk reached the front right (750, 487), the front left (713, -463), in front of the desk (-87, -463),
    and both shelf rows; no crash or assert lines in any run.
  - Seek artefacts (not the game): a long --seek keeps steering and tapping, so it can move a SELECT's cursor and pick
    "Not now", or run on into the menus; the runs above use short seeks and explicit presses.
- **Pictures:** work/out/library_20261112/room/: layouts_2x.png (the two layouts), final_room_2x.png (the room's
  picture at 2x), ingame_hd2x_gabumon_watching.png (in game at 2x with the HD pack: the Tamer to his right, Gabumon
  turned to him), ingame_hd2x_arrival.png, ingame_talk_and_menus.png, ingame_gabumon_watching_walk.png,
  ingame_shelf_cancel_backdoor.png, ingame_left_shelf.png.
- **Not done / open:** Gabumon's own HD art and the partner's size are as before; the plants are simple low-poly
  leaves (read as plants at 1x). The room's name card stays "Library" (name 74). [I] Outside the +-1600 square he
  would go back to his waypoint AI; the square covers the floor the Tamer's centre can reach but for a thin strip
  at the very front edge (x > 1280; the floor ends at 1400, his centre stays a radius short of it).

### 30.107 Small changes 2026-11-14: Diaboromon waits at the back of the Data Arena; Gabumon watches the Tamer [me]

- **The user:** "I think diaboromon should be at the back of the room, then we see him walk to the middle before the
  fight".
- **Changed (DATAARENA.dws; backups work/out/final_area/arena_walk_20261114/backup/):**
  - Section 0xFE, every visit by the gate's script warp: Diaboromon is moved to the far end (0, 1430) in one tick and
    turned to the Tamer. The camera goes to him (40 ticks), holds 20 and comes back to the Tamer (30).
  - New section 60, a step-on band across the whole floor at z -1200 .. -1000, 500 in front of the arrival. It comes
    from the registry's coll_cells on screen 243, cells [[34, 60, 32, 2]] (the floor is tx 34-65); the Tamer cannot
    reach the far end without crossing it. The camera goes to him, he walks to (50, 550) with the camera along, turns
    to the Tamer, then `JUMP_TO @fight`: the old talk body, i.e. camera (0, 0), his line, the partner to (50, -450),
    the Tamer to (-950, -850), the set party, the battle. Guard: !789. No pstat is needed, because the scene always
    ends in the battle.
  - Section 5 (talking to him): jumps to the same walk-in.
  - Trigger 779 (the old first-visit walk) is no longer used.
- **Checked [V], hidden runs on g11_test (the 23:20 build, which carries it), copies of the g11_test card:** 789 cleared,
  765 set, warp to 242:1, then CHAMBER section 0x3E (the gate) -> 243.
  - Arrival: he stands at (0, 1430) facing the Tamer; the pan goes to him and back
    (arena_walk_20261114/ingame_1_arrival_current_build.png).
  - `--seek-tile` onto 60 at (-50, -1150): the camera goes to him, he walks 1430 -> 598, turns, says his line (Cross),
    the Tamer goes to (-906, -865) and the partner in front of him, game state 3 -> 1, the battle
    (ingame_2_walk_and_fight_current_build.png).
  - Not run: a loss and the return visit (the same path [I]), PS1.
- **Gabumon in the library** watches the Tamer (follow mode 2, range 1600; the agent's §30.106).

### 30.108 The library, round 5: Gabumon at the site's left, the first-look scene, the door up the steps, the room's arrival; WaruMonzaemon's new lines tested (2026-11-15) [agent]

- **The requests (the user, playing g11_play, 2026-11-15; via the coordinator):** (1) "gabumon should be on the left
  side of the building while it's being built" (and watch the Tamer, follow mode 2); (2) "when we approach the library
  for the first time, it should pan the camera over it and we should go 'Look! The library is done.'" (once, also in
  saves that already have the finished library); (3) "we should be able to walk closer to the door before entering the
  library" (the door step-on up on the landing, the steps walkable); (4) "we should spawn in the library facing like
  we came from the outside, and just by the door"; (5) the coordinator's market.dws change to test: WaruMonzaemon at
  the fountain (55, section 0x0F), the Tamer thinking (slot 0x10) instead of objecting, and WaruMonzaemon's new replies
  ("a different man ... the construction business").
- All on g11_test, one build; g11_play untouched (the user is playing it). Backups before any change:
  work/out/library_20261112/backup_20261115_lib5/ (fc_south.json, FCS01.dws, file_city_south.json, market.dws,
  library.py, library_room.py, make.py, library_dws.py, the L looks' look.json and collision.png, the room's
  screen.json); the coordinator's own backups of fc_south.json / market.dws: backup_20261115_gabu_waru/.
- **(1) Gabumon at the building site's left [V data; in-game below].** fc_south.json record 2 (from 209 slot 1): pos
  (-2250, 1520) (was (-890, 1744), right of the steps), rotation 3584 (down-right, at the meadow), set follow_mode 2,
  tracking_range 1500. The spot: look 0L cell (27, 34), walkable, on the dirt at the scaffold's lower-left foot,
  picture (113, 142); the cells below it (tz 35-36) are ones the Tamer's centre can stand on, 100-200 from him; the
  red disc (a picture feature) is at (-2561, 1245), cell (24, 37), 380 away. The base hash covers only the picture
  and palettes, so the record moved without remaking any look. FCS01.dws's head comment updated.
- **(3) The door up the steps [V cells].** fcs_looks/library.py (finished only; the site look 0L is unchanged: its
  door cells stay at the foot, arrival 4 (-1530, 1578), FCS01's walk-back target (-1550, 1550)):
  entrance_cells(): the door step-on (54) on the landing, 0-260 out from the doors, |a| <= 250 along the facade
  (13 cells); a walkable lane over the rest of the landing (|a| <= 250: between the inner columns at +-320, radius
  48) and down the steps (|a| <= 420); arrival 4 at the foot of the steps, 130 out (-1614, 1759), facing out (3812).
  The base meadow is blocked under the library (its old trees), and apply_art only ever blocked cells, so look.json
  has a new optional "open" list (52 cells) that map_kitbash.apply_art clears first (looks without it unchanged;
  backup of the old map_kitbash.py in the backup folder). make.py: opens them, the door cells, the band (2).
  Picture check (scale figures, 300 high, drawn at y = 0 along the lane over look 1L): a figure on the landing's door
  cells stands in the doorway between the inner columns, none of the lane's figures overlaps a column; on the steps
  a figure shows a few pixels lower than the step's top (the landing is 90 up).
- **(4) The room's arrival [V data].** library_room.py: ARRIVAL = (-950, 550, 3072): right in front of the back door,
  facing into the room (3072 = +x, towards the camera); the back door's 0x52 cells now only x < -1000 (the column
  against the wall, which the Tamer can't stand on, and the one he can), so the arrival is on floor, not on the
  press-X: pressing Cross on arrival does not send him straight back out. Picture and images byte-identical; static
  check: all 442 walkable cells reachable from the arrival, 5 door cells he can stand on.
- **(2) The first look [V cells].** FCS01.dws section 55 (new): once (trigger 764), with 217 and the library finished
  (70 / 717 / 790): the Tamer is held (PLAY_ANIMATION slot 0x00), MOVE_CAMERA_TO (-1780, 2000) (the ground point under
  picture (160, 120): the view then holds the whole facade), 50 ticks, a 20-tick hold, Tamer slot 0x18 (retail's
  curious look, e.g. "Anybody home?" at the big house) and "Look! The library|is done.", then the camera back to him.
  Section 54 sets 764 too (going in: coming back out never plays it). devmenu.c's "Gabumon joined" row also clears
  764 (with 634 / 635). Trigger 764: all retail-free bits outside the fragments' 636-639 / 641-649 are taken (NOTES
  §30.6 / the 11-12 scan; 769 since taken by the visions); 770 (old city speech) and 779 (old arena walk) may be set
  in old saves, so the user's save might never play it; 764 is the raised-flag slot of type 223 (721 + type - 180),
  and no species has a type above 210 (NUM_DIGIMON 211): nothing sets it [V g5_patch_sources.py setDigimonRaised].
  It collides only if species reach type 223.
  The band: library.first_look_band(), step-on 55 on walkable cells 1150-1320 from the foot of the steps all round
  (on the right past the facade's line to the trees at the top, between the library and arrival 0), off every
  arrival by 300+; where the crater comes nearer (3L, 4L) the band comes in so it keeps clear of the crater's cells
  (it can't be a rim / ring cell): 69 / 69 / 59 / 38 cells in 1L / 2L / 3L / 4L (inner radius 1150 / 1150 / 943 / 637:
  the crater's nearest cell is 2186 / 1680 / 1233 / 927 from the foot of the steps). Check (flood from arrival 4 over the other walkable cells): reaches no
  other arrival in 1L-4L, so every walk to the library crosses it. (A first version stopped at the facade's line
  and left a gap at the top by arrival 0; a second crossed the crater's rim cells in 3L / 4L: both fixed before the
  build.)
- **Remade [V]:** make.py 1L 2L 3L 4L (make_looks_lib5.log, 9 min): pictures byte-identical to the backups (so the
  HD tiles stand), library blocked cells 80 -> 47, door cells 13 on the landing, 52 opened, arrival 4 free in every
  look. library_room.py A: the room's picture and images byte-identical. 0L not remade (unchanged).
- **Built g11_test 2026-11-15 00:39 [V]:** g3_build (log g3_build_g11_test_lib5.log; 00:36:55-00:39:30): problems 0,
  "52 cells opened" on the four L looks, market.dws's new text assembled (WaruMonzaemon's lines); native_build
  (native_build_g11_test_lib5.log): compiled 1 of 154 (devmenu.c), 0 failed, 0 warnings; exe 00:39:55. One build.
- **Hidden runs on copies of the g11_test card, that build [V]** (pictures: work/out/library_20261112/tests_phase5/,
  each labelled with the build):
  - (1) 217, prosperity 65 (look 0L): Gabumon at (-2250, 1520), the scaffold's left foot, beside the red disc but
    not on it; his rotation follows the Tamer (3019 -> 3397 -> 3283 -> 3348 as the Tamer walks down, right and back);
    the Tamer walks up and talks from 260 away: "I'm working on a library!", "Every book in it will be about
    digivolution...", today's Champion. 1_gabumon_site_left_hd2x.png (HD 2x), 1_gabumon_site_talk.png.
  - (2) 217, 717, 75, 764 clear, look 1L, from the market path (arrival 0): the band at (-784, 2728), 550 from the
    arrival; the Tamer held, the camera pans left to the library (the view holds the whole facade), holds, "Ax: Look!
    The library|is done.", the camera back to him, control back (state 0) at once. Look 4L (798): the band at
    (-984, 2128) (729 from the steps), the same scene; the Tamer's slot 0x18 is an arm-out "look there" gesture.
    2_first_look_1L.png, 2_first_look_4L.png. Once: after going in (764 set) the walk away from arrival 4 across the
    band plays nothing (3_4_out_and_away.png).
  - (3) from arrival 4 (-1614, 1759, at the foot of the steps, facing out) the seek walks up the steps and across
    the landing to (-1827, 2321), the door cells between the inner columns, and the library loads; in HD 2x the
    Tamer stands on the steps and then in the doorway; no column hides him or is drawn over wrongly (the big
    partner follows him onto the steps). 3_door_up_the_steps_hd2x.png.
  - (4) in the library: arrival 0 at (-950, 550), facing into the room (3072), right in front of the back door; the
    partner appears behind him in the doorway, Gabumon at the desk turned to him. 4_room_arrival_hd2x.png. The back
    door: walking against it reaches (-1050, 550) (the door's press-X) and out to the meadow's arrival 4.
  - (5) market, 55, 720 / 717 / 790 / 629 cleared: unmet (270 clear): his four lines, the Tamer's thinking pose
    (slot 0x10, hand to chin, seen from behind as he faces WaruMonzaemon), "Hmm... You're not up to|anything fishy,
    are you?", "Fishy? Me? I'm a different|man these days.", "I've gone into the|construction business.|Towers are
    my specialty.", "Come back when the city|has grown a little more..."; met (270 set): "Ah. The Tamer from|Toy
    Town...", "Toys break so easily...", "A tower, south of here...", "Have you ever listened...", thinking, "...fishy
    again,|are you?", "Fishy? Not at all. I'm a|different man now, Tamer.", the construction box, "Come back...".
    (The met path's "WaruMonzaemon?! What are you doing in File City?" (unchanged) went by between my presses.) The
    DW1 font sets ". " and ", " tight ("all.I'm", "now,Tamer"), as in retail text. 5_waru_unmet.png, 5_waru_met.png.
  - No crash / assert lines in any run.
- **Open / for the coordinator:** trigger 764 (see (2)) is my pick: change it if the fragments' range should give one
  up instead. A save whose Tamer is already inside the band without 764 (only by coming out of the library after
  going in with an older build) plays the scene when walking away from it. The Tamer is not turned towards the
  library: he faces the way he walked, which on an approach is towards it. g11_play: its build reads the same art
  folders (work/out/fcs_looks/look1L-4L, work/out/library_room/LIBRARY), so it picks all of this up.

### 30.109 A visible exit for the Battle Tower's room (2026-11-15) [agent]

- **The request (the user, 2026-11-15, via the coordinator):** "Battletower needs an exit at south of the building
  with warumanzemon. I'm talking visual, since there is an invisible exit that can be used." Screen 241, BTOWER
  (green) and BTOWERP (purple, from 9 wins), pictures by work/tools/tower_arena.py (arena_drafts.py draft A); the exit
  is step-on 52 (the warp pad home to File City South) on cells at the ring's near edge, bottom middle, picture about
  (300-340, 425-445), with nothing drawn there; arrival 0 just above it, facing up.
- Plan: 2-3 drafts at that spot in the room's dark-steel style (green / purple), pick one, build it into both
  folders through tower_arena.py, put the 52 cells on it, keep arrival 0 next to it facing into the room, keep the
  crowd's eyes (eyes.json) and everything else, HD tiles for both pictures, g11_test, hidden runs.
- **Baseline [V]:** tower_arena.py run as it was into a scratch folder reproduces both folders byte for byte
  (background, collision, screen.json, eyes.json, render), so the regenerated pictures differ only by the exit.
  Backups: work/out/tower_exit_20261115/backup/ (BTOWER, BTOWERP, tower_arena.py, arena_drafts.py, TOWER.dws).
- **Drafts [V], work/out/tower_exit_20261115/drafts/exit_drafts_2x_labelled.png** (the near edge at 2x, green and purple,
  today's picture first): new work/tools/tower_exit.py ray-traces the exit at draft A's supersampling into its picture
  and light (so draft A's bloom lights it like the rest), through its camera; arena_drafts.draft() takes an optional
  `exit` (None: unchanged; the materials are not touched, so the crowd's eyes stay put).
  - A: a break in the lip's light strip, a five-step stairway down off the ring towards the picture's bottom edge
    (each tread's nose lit), two small lamp posts either side of it on the ring's edge (lit caps, light pools), and
    at its top a lit plate with two chevrons pointing out.
  - B: a gate frame at the edge (posts, lintel, lit inner edges) over the same plate.
  - C: the plate alone, three chevrons, the strip brightened under it.
  - **Picked A.** It is the only one that reads as a way off the ring and down: the stairway leaves the ring at the
    bottom edge where the user expects the south exit, the gap in the strip and the lit treads catch the eye even at
    320 x 240, and the plate marks exactly the cells that take you out. B's gate frame is 600 high at the near edge,
    so its posts and lintel stand in front of the floor behind them where characters (drawn at y = 0 over the
    picture) would show over it; C is a floor marking only and reads as a pad, which the old invisible pad already
    was. The posts in A are 320 high and 330 out to each side, clear of a Tamer walking down the middle.
- **Built into both folders [V]:** tower_arena.py passes exit A. The step-on 52 is now the plate's cells
  (|x| <= 230, z -2790 .. the edge: cells x -200..200, z -3100..-2800, 12 cells, past WALK_R so they are opened for
  it); the old pad cells round (0, -2550) are plain floor. Arrival 0 moves from (0, -2150) to (0, -2550), just above
  the plate, facing into the room (2048). TOWER.dws section 52: the Tamer now walks on to the plate's middle
  (0, -2950), towards the stairs, before the warp (was back to the old pad (0, -2554)). eyes.json byte-identical in
  both folders. The render before quantising changes only below y 364 (the exit and its glow); the re-quantised
  256-colour palette moves 672 / 144 pixels elsewhere by up to two 5-bit steps (BTOWER / BTOWERP).
- **HD [V]:** the built container's BTOWER / BTOWERP pictures (screen 241 -> MAP17_*) equal the folders' pixel for
  pixel; RealESRGAN_x4plus (cuda, tile 128 / pad 16), grain 0.7 / 1.5, hd_tiles pack (20 tiles each), merged into
  work/out/hd/pack (index 15306 -> 15346 lines; backup work/out/tower_exit_20261115/backup/hd_pack_index.txt): the
  green tiles in MAP17_BTOWER_2 (the old MAP17_BTOWER folder has the old palettes), the purple in MAP17_BTOWERP. The
  old tiles (MAP17_BTOWER, MAP17_BTOWERAP) stay: g11_play still has the old pictures until it is rebuilt. Work
  folder work/out/hd/tower_exit_hd_20261115 (extract, x4_grain, pack). In game at 2x with the pack: the exit drawn
  from the new tiles.
- **Built g11_test 2026-11-15 21:07 [V]:** g3_build (log work/out/tower_exit_20261115/g3_build_g11_test.log;
  20:57-21:06, slow: four audit agents were reading work/out/species at the time): problems 0, the ten screen-241
  files (BTOWER, BTOWERA-D, BTOWERAP-DP, BTOWERP), G11 eyes 62 / 195 pairs as before; native_build
  (native_build_g11_test.log): compiled 0 of 154, 0 failed, 0 warnings.
- **Hidden runs on copies of the g11_test card, that build [V]** (pictures in work/out/tower_exit_20261115/tests/,
  each labelled with the build):
  - From File City South (arrival 2 at the ramp's foot, 717, look 1) onto the tower's door: screen 241 at arrival 0
    (0, -2550), facing up; the exit in view below him (HD 2x: 1_exit_in_game_hd2x.png).
  - Onto the exit: the Tamer reaches (-36, -2836), the plate's first row, step-on 52 walks him on and the room
    warps to File City South's arrival 2 (723, 203) (2_green_in_and_out.png).
  - Purple (798 set): BTOWERP with the purple exit, out to the meadow's look 4 the same way (3_purple_in_and_out.png).
  - A floor's fight (799 cleared so the host is there; host's section 5 run from the test hook): "Welcome to my
    Battle Tower...", "Floors cleared: 1...", the floor menu, "Then step into the ring!", the warp to arrival 1
    (0, -900), floor 1's two opponents, "Floor 1! Fight!", the battle HUD (4_fight_still_starts.png).
  - No crash / assert lines.
- **Notes:** at arrival 0 a big partner (this card's is the spider-like Infermon) appears behind the Tamer, i.e. on
  the exit's plate; the stairway and posts still show around it. If that bothers the user, arrival 0 can go up to
  about (0, -2350) (a 2-minute change: tower_arena.py ARRIVALS, then a build; the pictures would not change). The
  host stands at (0, 2000), the ring's far side (as before). The old invisible pad's cells round (0, -2550) are plain
  floor now.
- **Files changed** (backups in work/out/tower_exit_20261115/backup/): work/tools/tower_arena.py,
  work/tools/arena_drafts.py (an optional `exit` argument; without it nothing runs differently: the hook is skipped), work/maps/
  TOWER.dws (section 52's walk target, the header comment); new work/tools/tower_exit.py; regenerated
  work/out/tower_arena/BTOWER and BTOWERP (eyes.json byte-identical); HD pack as above.
- **Arrival 0 moved up (the coordinator, 2026-11-15: "move arrival 0 up so a big partner doesn't spawn on the
  plate"; draft A final) [V data].** Measured on the earlier run's shot: with the Tamer at (0, -2550) this card's
  Infermon stands about on his spot and its legs reach about 400 towards the camera, to z -2950 (picture y 465),
  over the plate (top edge z -2790, picture y 454). Arrival 0 is now (0, -2200), facing into the room (2048): the
  legs should end near z -2670 (picture y 445), clear of the plate and the stairs. Nothing else used the old spot:
  TOWER.dws's only arrival-0 use is the reset warp after a won fight (WARP_TO 0xF1 0, "the Tamer at the ring's near
  edge"); the meadow's tower door warps to it too; fights start at arrival 1 (0, -900), unchanged; the ring's middle
  cells (54 / 55, radius 950 round (0, 100)) are 2300 away. Regenerated: background, render, eyes.json, collision
  byte-identical to the previous build's folders (so the HD tiles stand); only exit 0's spawn changed. Backups of
  that state: work/out/tower_exit_20261115/backup/v2/ and tower_arena_v2_before_arrival.py.
- **Rebuilt g11_test 2026-11-15 21:21 [V]:** g3_build (g3_build_g11_test_v2.log; 21:17:22-21:21:03) problems 0;
  native_build (native_build_g11_test_v2.log) 0 of 154 compiled, 0 failed, 0 warnings. Hidden run on a copy of the
  g11_test card (Infermon partner), HD 2x: from the meadow's arrival 2 onto the tower door, screen 241 at (0, -2200)
  facing up; Infermon stands with him and its legs end above the plate: plate, chevrons, posts and stairs fully in
  view; the seek walks down to (-36, -2836) on the plate, step-on 52, back in File City South at (723, 203); no
  crash / assert lines. Picture: work/out/tower_exit_20261115/tests/5_arrival_moved_hd2x.png (labelled with the
  build). The earlier tests/1-4 pictures are from the 21:07 build (arrival 0 then at (0, -2550)).

### 30.110 Animation audit of the 31 added Digimon (2026-11-15) [agents + me]

- **The user:** "Look for broken or missing animations in all added digimon". There were four read-only agents: a
  measuring checker (new work/tools/species_anim_check.py: 1,371 slots, 240 flagged, each looked at) and three visual
  reviewers.
- **Results:** work/out/anim_audit_20261115/SUMMARY.md, with metrics/report.md and the visual_b / c / d sheets.
- **Missing slots:** none.
- **Shared causes** (one fix each covers many species):
  - Loops drift every cycle (0x13 / 0x19 / 0x17 / 0x18) on the 16 species built 11-01. §29.13's loop fix was never
    applied to them.
  - 0x2C get-up = the victory cheer (standard_moveset "0x2c": 10).
  - The faint 0x2B starts lying.
  - 0x0B (the DW2 cheer) snaps from the idle pose.
  - Techs end far from the battle idle.
- **Checked in game [V]:**
  - Veemon (type 181) tumbles in 0x13.
  - Infermon's sleep 0x09 tears apart and sinks.
  - Note: type 180 is Veedramon (the older G1 species, no drift), not Veemon; species.json counts from 181.
- **Status:** reported to the user; fixes not started.

### 30.111 Animation fixes, round 1: the shared problems on the 21 DW2 species (2026-11-16) [agent]


Scope: DW2-built species VEEM GAZI GIZA FLAM RAID GOMA CAND FLOR CRAB KIWI TRIC TAPI APEM DOLP DEMI MUSH SABR,
WARG, and the Mega Cup trio MGRU SERA MAGN (battle slots and techs only). Not the glTF ones (KERA INFE DIAB DIAX).

Backups: work/out/anim_fix_20261116/backup/ (coordinator: species/, species.json, standard_moveset.json,
dw1_new_species.py, glb_skin.py); mine: backup/b/dw1_anim.py.

#### Log
- started: reading the builder (dw1_new_species.py build_anims), dw1_anim.encode / close_loop, the checker.
- builder (dw1_new_species.py, DW2 path only, gated `not glb`): complex_loop_back_dw2 (loops with an intro: intro +
  one template cycle + eased return to frame 1; root returns too), slots_dw2 0x2B fall:22 / 0x2C rise:90 (DW2 knock-down
  and get-up, eased from / to the battle stance 0x21, lifted onto the floor, at least DW2's own pace), ease_dw2 0x0B /
  0x2A [8, 6] from / to the home idle, tech_ease_dw2 (linear, in 6 before the strike, out 10 after the strike, the late
  release and a melee tech's measured hit; frame count kept), share_dw2 0x15 -> 0x2C where the template shares them.
- standard_moveset.json: those keys; KIWI (0xc6) and MUSH (0xdb) praise with the template's own 0x0B (structural).
- species.json: WARG max_mmd 524288 (his builds were native-sized since 10-28; at the PS1 budget x1 -> x3).
- scratch builds work/out/anim_fix_20261116/scratch_b/v6 checked: no loop drift > 7, 0x0B/0x2A/techs start and end
  0.00 from home, 0x2B starts 0.00, 0x2C ends 0.00-0.02.

#### Final (2026-11-16 ~18:30), rebuilt into work/out/species with build_species_batch.py (V-pet sprites re-applied; TIMs
byte-identical to the backups; techs / positions / heights / skeletons unchanged except WARG tech_dw2[8] 80 -> 50 in
the json only: 0x36 plays 0x34's blob)
Species: VEEM GAZI GIZA FLAM RAID GOMA CAND FLOR CRAB KIWI TRIC TAPI APEM DOLP DEMI MUSH SABR WARG MGRU SERA MAGN.
Sizes (MMD B, tolerance body/techs) old -> new:
VEEM 98228 6/8 -> 98110 6/8; GAZI 97098 2/8 -> 98704 2/8; GIZA 96420 1.5/8 -> 96380 1.5/8; FLAM 99752 2.5/8 -> 99060 4/8;
RAID 99334 2.5/8 -> 99196 3/8; GOMA 74056 -> 76376 (1/1); CAND 72982 -> 78946; FLOR 75486 -> 83658; CRAB 99516 -> 81488;
KIWI 95926 1/1 -> 99526 1/1.5; TRIC 98404 1/8 -> 96156 2/8; TAPI 76804 -> 87352; APEM 92716 -> 99774; DOLP 97360 1/1 ->
97350 1/1.5; DEMI 97514 -> 98126 (2.5/8); MUSH 71294 -> 78974; SABR 96376 1/6 -> 99034 1/8; WARG 124366 1/3 -> 136386
1/1 (native room, species.json max_mmd); MGRU 95608 -> 103444, SERA 148628 -> 163510, MAGN 132298 -> 142596 (512 KB).
All PS1-budget ones <= 100,352.
Checker: before check_before_b/, after check_after_b/ (+ compare_vs_before.txt, summary_round1.txt). FLAG 210 -> 165.
Loop drift (engine port, 6 cycles, every forever loop incl. 0x19): 0.0 units on all 21.
Before/after sheets: work/out/anim_fix_20261116/b/.
Open / not done: FLAM 0x2C get-up is DW2's kip-up (a leap with a flip, airborne 200) - FLAG for a 78-degree bone turn;
RAID 0x35 pop at tick 38 (its DW2 release, was 0.32 now 0.36 of height); weak gestures where the template's are weak
(GIZA / DEMI / DOLP 0x19, CAND 0x13 / 0x18); APEM victory 0x2A still a held pose (its template slot is complex, so the
builder holds the cheer's first pose: not one of the five); WARG own slot_frames gestures untouched.

### 30.112 Animation fixes, round 1: Keramon, Infermon, Diaboromon and the boss (2026-11-16) [agent]


Started 2026-11-16. Scope (coordinator): INFE sleep 0x09; DIAB/DIAX claws under the floor (0x0E/0x0F-0x12/0x22, 0x13,
0x0C, 0x19, 0x15, 0x1B, 0x29, idle tips); shared: 0x2C get-up (clip 90), 0x2B faint, 0x0B/0x2A ease to idle, KERA
0x28 hit front. Optional: KERA sleep, DIAB Muscle Charge, INFE Poison Powder.
Owned by the other agent (don't edit): standard_moveset.json, dw1_new_species.py (DW2 path). Backups of species/,
species.json, standard_moveset.json, dw1_new_species.py, glb_skin.py: backup/ (made by the coordinator).

#### Plan
- Ship by species_slot_splice.py SLOT=FILE into the live models (every other slot byte-identical), and record the
  frames files in species.json "slot_frames" so a full rebuild reproduces them. Frames made by a new generator
  (work/tools/glb_round1_fixes.py) from the live builds' own slots and the glTF clips.

#### Log
- Scratch builds: the backed-up dw1_new_species.py (backup/) run through a runner with work/tools on the path, a
  scratch copy of the backed-up standard_moveset.json with slots_by_dw2[KERA/DIAB/DIAX]["0x2c"] = 90 (bd03, the
  get-up), decomp root games/dw1 (read-only). KERA: TMD and skeleton identical to the live build, every slot but 0x2c
  byte-identical (so the live build is reproducible; the get-up clip is taken from this scratch build).
- New tool work/tools/glb_round1_fixes.py (frames files per fixed slot, from the live build's own slots; header
  explains each fix). Get-up clips: scratch builds with the get-up clip at its own speed (KERA: slots_by_dw2 0x13=90
  with 0x13 taken out of retarget_complex_loop_slots, a one-shot complex slot then plays its clip at its own length;
  DIAB / DIAX: 0x07=90). Everything else from the live slots.
- Verified (out/anim_fix_20261116/d/verify_d.py): TMD equal, only the intended slots changed, encoding error <= 1.0
  degree / 1.3 units against the frames files.
- Installed 18:21: work/out/species/{KERA,INFE,DIAB,DIAX}/<STEM>.MMD (spliced, every other slot byte-identical) and
  their .json (mmd_size, "spliced" note). Frames files: work/species/{kera,infe,diab,diax}_*.frames.json (57 new).
  species.json: "slot_frames" entries added for the four (KERA / INFE new keys, DIAB / DIAX merged into the walks';
  notes in "_slot_frames" / "_slot_frames_round1"). Sizes: KERA 146,262 -> 149,192; INFE 305,812 -> 289,626;
  DIAB 181,394 -> 194,170; DIAX 184,226 -> 195,834 (budgets 256 / 384 / 256 / 256 KB).
- Iterations after the first install (all verified, then installed again, last 18:32):
  - The audit checker (check_after_d) showed new one-tick pops in DIAB/DIAX 0x15, 0x16, 0x29: the hand tip about the
    wrist took its axis from the lowest claw point, which hops between the claws. Tipping is off (TIP_HANDS = False):
    only the two-bone IK lift (straight up) and body lifts, smoothed. The pops are gone.
  - The idle's claws and feet, now on the floor instead of under it, slid with the sway (checker: 116 units over the
    17-tick cycle): plant_hands holds each wrist / ankle at its mean ground spot and the hand / foot at one turn in the
    idle loops 0x00 / 0x21 and 0x01. Checker: ok.
  - End pins: a slot that starts / ends on the idle starts / ends on the corrected idle exactly (6-frame blend, then a
    second lift pass); other one-shots keep their own corrected ends. The residual lift in the writer is smoothed.
  - DIAB praise 0x0B: ticks 5-44 left as built (roof scene). The switch to 0x14 on tick 44 still differs by up to 10
    units at the claw tips (the slot is re-encoded: ~1 degree of encoding noise); 0x14 left alone.
- Reproducible: a scratch rebuild (backed-up builder + backed-up moveset + today's species.json) gives KERA / INFE
  slots byte-identical to the installed splices (only the storage order of the animations differs).
- Checker (ok / minor / FLAG): KERA 17/24/2 -> 17/24/2 (its 2 FLAGs are 0x17 root travel and the Boom Bubble pops,
  untouched); INFE 7/30/9 -> 11/28/7 (0x09 sleep and 0x2B faint FLAGs gone; the rest are techs' scale tucks and 0x0A);
  DIAB 14/35/4 -> 25/24/4; DIAX 15/34/3 -> 26/23/3 (left: 0x06 roof sway by design, 0x09 the 'lie:100' sleep's
  one-tick pop at tick 23, 0x1D frozen script slot, Counter pops: all as before).
- Rebuild check for DIAB / DIAX: every slot byte-identical to the installed splice except 0x07 (unhappy gesture), whose
  one sound cue lands on tick 16 in a rebuild instead of 13 (dw1_new_species.slot_frames_blob re-times the template's
  cue from SkullGreymon's 41-tick slot to the file's 51; the built own-clip slot kept it unscaled). Harmless.
- Files: tool work/tools/glb_round1_fixes.py; frames files work/species/{kera,infe}_*.frames.json and
  work/species/{diab,diax}_*_ground / _praise / _faint / _getup / _muscle_charge.frames.json; sheets, verify_d.py,
  verify_after.txt and the slot maps ({kera,infe,diab,diax}_slots.json) in out/anim_fix_20261116/d/; checker report in
  out/anim_fix_20261116/check_after_d/. render_d.py (anim_audit_20261115/visual_d) got --tag for the caption.

- **Checked in game [V, me]** (g11_test 2026-11-16 18:40): Veemon (181) stays upright through its unhappy loop (anim_fix_20261116/ingame_after_veemon_unhappy.png); Infermon lies down cleanly (ingame_after_infermon_sleep.png). g11_play rebuilt with round 1 and the tower exit.

### 30.113 Animation fixes, round 2 (2026-11-16 to 11-18) [agents E, F, G]

- **The user:** "go" (2026-11-16) to round 2. FLAM's get-up became a plain rise: the user dislikes backflips.
- **Set-up:**
  - Backups are in work/out/anim_fix2_20261116/backup/ (species/, out_species/, tools/).
  - The agents' logs are e/notes_e.md, notes_f.md and notes_g.md.
  - Sheets are in e/sheets/, f/sheets/ and g/sheets/.
- **F (DW2 hit reactions; work/tools/dw1_mgru_hits.py extended with per-species tables and a per-slot pivot):**
  - SABR, CRAB and DOLP 0x28 / 0x29 are a recoil from their own battle stance (frames files work/species/
    {sabr,crab,dolp}_hit_{front,back}.frames.json; species.json slot_frames).
  - DOLP no longer splits in two. His clips scale his root parts by 1.15, so frames files got an optional "scale"
    key (dw1_new_species.slot_frames_blob; files without it build byte-identical).
  - MGRU 0x28 / 0x29 and RAID 0x29 were regenerated with a toe pivot (they sank 24-55); RAID 0x28 is unchanged.
- **G (glTF species; new work/tools/glb_round2_fixes.py; spliced into work/out/species 2026-11-16 21:56, every
  other slot byte-identical):**
  - **KERA walk / slow walk / run (0x02 / 0x03 / 0x04 = 0x23 / 0x24):**
    - It now hops on its one stalk, with the claw foot planted. It has no legs to step with, and the glTF's br01
      is a glide.
    - The root moves at an even pace.
  - **INFE Poison Powder 0x36:** it now crouches, rears with a shudder, then puffs on the strike tick. No scale,
    and the feet are planted.
  - **DIAB / DIAX 0x28:** now the glTF flinch bd01, then the battle idle. 0x29 is eased in and out of the idle.
  - **KURA 0x13 / 0x18 / 0x19 / 0x2E:** bone 1 is lifted so the skirt rests on the floor.
    - These are patched directly in the MMD, because KURA's rigid builder ignores slot_frames.
    - The species.json note gives the re-apply command.
  - **Regenerating:** use the pre-round-2 builds in backup/out_species, or DIAB / DIAX 0x29 is eased twice.
- **E (DW2 builder: dw1_new_species.py and standard_moveset.json; installed 2026-11-18 ~18:57 with
  build_species_batch.py):**
  - Rebuilt 18 species: VEEM GAZI GIZA FLAM RAID GOMA CAND FLOR CRAB KIWI TRIC TAPI APEM DOLP DEMI MUSH SABR MGRU.
    These include F's hit files.
  - **New floor pass (FloorPass, moveset "floor_dw2"):**
    - A body part under the floor lifts the body. A limb is lifted by two-bone IK (fold axis kept coherent over
      time). A one-bone part swings up.
    - Lifts are smoothed over time. Idle-pose first and last frames are kept.
    - It applies only to slots that sink deeper than the template's own slot, plus every sleep.
    - Walks only for RAID and MGRU: on the others, the bytes push VEEM / FLAM over the 100,352 budget.
    - Never applied to WARG / SERA / MAGN, the home idles, techs or slot_frames slots.
  - **Sleeps 0x09:**
    - TRIC: Monochromon's own sleep.
    - KIWI: Kokatorimon's roost.
    - GIZA / GOMA / APEM / CAND: a new "rest" (the body settles, the head droops; CAND floats down).
    - FLOR: keeps its lie-down, its legs on the floor.
  - **Other slots:**
    - GOMA walks: a procedural flipper-rowing gait.
    - APEM victory 0x2A: Ogremon's club raise, eased in and out.
    - FLAM 0x2C (and 0x15): "rise:crouch", no flip.
    - DOLP scold 0x0C: Whamon's own.
  - **Checker FLAGs:** 155 -> 79 on the 18; 194 -> 114 over all species.
  - **Round 1 still holds:** no drift; eased ends; 0x2B starts standing; 0x2C ends on the stance.
  - **Sizes:** all PS1-budget MMDs are <= 100,352 (VEEM 100,190); MGRU is 107,076 in its 512 KB.
- **Open:**
  - The other DW2 walks still sink 30-90: budget.
  - GOMA's walk is still "feet skate" in the checker.
  - GOMA 0x16 / 0x28 jump in the template retarget.
  - GAZI and TRIC idles sit a little under the floor.
  - KIWI roosts briskly.
  - Small one-tick turns (minor): GIZA 0x29, GAZI 0x09, MGRU 0x13 / 0x18.
  - CAND's candle base.
  - KERA Boom Bubble.
  - DIAB / DIAX: sleep pop, 0x1D, Counter, block.
  - KURA 0x15 / 0x17 / 0x29.
- **Status:** seen in game through the F1 Anims tour: every listed slot played (agent H's run4 on g11_test, built
  2026-11-18 19:09), and part "Round 2 (sleeps, care)" on the user's save copy with g11_play (see §30.114).

### 30.114 The F1 "Anims" page: an animation player for the added Digimon (2026-11-18) [agent H + me]

- **The user (2026-11-16):** "you need to make me a dashbord for me to automatically play them up in game. In thr f1
  menue maybe? It autoevolves and does it? Maybe skip evolutoin scene to save time?"
- **Page 6 "Anims"** (devmenu.c, devmenu_game.c). Field only, with the Tamer free.
  - **Play the fixed animations < part >:** every part, Round 1, Round 2 (hits, glTF species), Round 2 (sleeps,
    care), Round 2 (walks, battle).
  - **Digimon / Only the added / Slot:** play one slot.
  - **Play every slot of X.**
  - **Root motion:** moves it with the camera following, or in place.
  - **Facing.**
  - **The review list:** Enter on an entry starts the tour from there.
  - **During a run:**
    - Right / Left: next / previous slot. Down / Up: next / previous Digimon.
    - Space: pause. R: replay. Esc: stop. F1: menu.
    - On the pad: the D-pad, Cross, Square and Circle.
- **How a run works:**
  - The partner is held (state 12) on a free spot in front of the Tamer. The Tamer watches and the clock stops.
  - Loops play 2-3 cycles; the root goes back between slots.
  - At the end or on Esc, the original partner, states, clock, camera and energy are restored. The game capped
    energy at the shown type's limit, so energy is kept separately.
  - Compare at the end: 0 differences.
- **Evolution page:** a new "Evolution scene on/off" row. Off evolves at once through EVL_applyEvolution, so stats,
  lifetime and the chart change as in a real evolution.
- **The list:** work/species/anim_review.json (69 entries, 120 slots, 4 parts). native_build.py gen_anim_review
  turns it into gen/anim_review_gen.c, so edit it and rebuild the exe.
- **Test options:** --wshot / --wshot-every (window shots with the caption). The window-shot buffer moved to the heap:
  the exe had gone 4 KB over its 16 MB window.
- **Log and shots:** work/out/anim_viewer_20261116/notes_h.md and b1922_*.png (exe 19:22:16).
- **Untested:** real keyboard and pad events (hidden runs use the same handler), screens other than 192, and the
  vanilla build.
- **g11_play rebuilt 2026-11-18 [V, me]:**
  - Backup: out/g11_play_backup_20261118/ (bin, cue, diff, exe, both cards). The user's card1.mcd was unchanged
    since 11-10 (md5 af6dd70e).
  - g3_build: 19:24:53-19:27:27, problems 0. The patch differs from g11_test's only in the egg chance (< 20 vs
    < 100).
  - Native: 24 files compiled, 0 failed, 2 warnings; exe 19:28:02; anim review 120 slots.
  - Save check (savecheck/, sheet savecheck_sheet.png):
    - The save copy loads (screen 192, WarGreymon).
    - The tour part "Round 2 (sleeps, care)" played entries 1-13 (seven sleeps, Gomamon / Gizamon care, Apemon
      0x0E).
    - Esc gave WarGreymon back, with 0 differences.

### 30.115 The added Digimon close their eyes when they sleep (2026-11-18) [agent I + me]

- **The user (2026-11-18):** "digimon needs to close their eyes when they sleep".
- **How retail does it [V, decomp + retail MMDs]:**
  - Op 0x3000 in an animation copies a stored eye frame over the face rect inside the Digimon's own texture
    (`MoveImage`).
  - Agumon and Gabumon keep four frames beside the face (angry, half-closed, closed, open). Patamon has two face
    rects.
  - **Every slot sets its face on frame 1.** Sleep 0x09 goes half-closed on f1, closed on f13, half on f18 and
    closed on f22.
  - The eyes reopen only because the next slot sets the face again; no other code touches it. Waking:
    partner.c partnerTickSleep, then the sleep menu closes and `startAnimation(partner, 0)` runs under the fade-in.
  - DW2 keeps per-model eye parts (open, half and closed frames, a random blink). Every DW2 species we use has them
    except Seraphimon.
- **Why the added species slept with open eyes:** g3_build strips the templates' texture copies. Some DW2 eye frames
  had been overwritten by the V-pet sprites (VEEM GAZI FLOR TAPI MUSH WARG MGRU). Others never made it into the
  256 x 128 slot (GIZA's closed frame, SABR's frames).
- **The fix: G15, `work/tools/g15_sleep_eyes_patch_sources.py`, edits src/main/anim.c, run by g3_build when
  species.json has "sleep_eyes":**
  - `startAnimation`, any slot of an added type (181+): copies the open eyes back. This covers the morning wake-up,
    scenes, battles and every F1 Anims switch.
  - `tickAnimation`, slot 0x09: half-closed on tick 1, closed in the middle (or species.json "close"), then Agumon's
    flutter (half 5 ticks later, closed 4 after) when the slot is long enough. The slot holds its last frame, so the
    eyes stay shut until the next `startAnimation`.
  - Why C rather than ops in the animations: retail's way (a copy in every slot) costs about 45 slots x 8 B and
    Veemon has 162 B left. The animations stay byte-identical, re-splicing 0x09 can't lose the eyes, and the frames
    stored in the model file need `LoadImage` anyway.
- **The frames: `work/tools/species_eyes.py`** (apply / check), driven by "sleep_eyes" in species.json.
  - **DW2 species:** DW2's own open, half and closed frames, re-read from DW2's texture and cut to the texels that
    change.
  - **Others:** derived from the open eye. The eye is filled with the surrounding skin, plus a dark lid line and a
    half-lid frame. "Down" is found from the model, because Dodomon's texture is upside down and Dorimon's eye is
    turned 90 degrees.
  - **Storage:** free texels in the texture (`MoveImage`, as retail), or after the model file's last animation
    (`LoadImage`) where three frames don't fit: TSUM, KURA, INFE, SABR. The offsets are relative to that block,
    because g3_build strips the rigid babies' MMDs and the block moves.
  - **Checks:** a record with a CRC goes into the build JSON, and g3_build refuses frames that a later rebuild
    overwrote.
  - **Other tools:** vpet_sprites.py keeps its sprites off the frames and the face rects. build_species_batch.py
    runs species_eyes before the V-pet sprites.
  - **Re-apply after a splice that rewrites a texture or model file:**
    `python -P -E work/tools/species_eyes.py apply work/out/species work/species/species.json work/extracted/dw2 STEM`,
    then `python -P -E work/tools/vpet_sprites.py apply work/out/species work/out/vpet STEM`.
- **Species:**
  - With DW2 frames: VEEM GAZI GIZA FLAM RAID GOMA CAND FLOR CRAB KIWI TRIC TAPI APEM DOLP DEMI MUSH WARG MGRU MAGN,
    and SABR (stored in the model file).
  - With derived frames: DODO, DRMN, KERA (in the texture); TSUM, KURA, INFE (in the model file). KURA and INFE had
    two little-used palette entries changed for the lid colour (39 and 5 texels moved).
  - **Infermon is a judgement call:** its eyes are eyeballs, so the closed look is plain white lids with no line.
    Remove its "sleep_eyes" to drop it.
  - Skipped: SERA (his face is his helmet; no DW2 eye frames), DIAB and DIAX (a mask with slits), DEGG (an egg).
- **Sizes:**
  - MMDs grew only where frames live in the model file: SABR 97,692 -> 98,500, TSUM 28,576 -> 37,808,
    KURA 53,104 -> 63,416 (all against 100,352), INFE 290,498 -> 292,868 (393,216). VEEM stays at 100,190.
  - TIMs stay 18,432 B. The V-pet sprites moved for VEEM GAZI KERA KURA, and each still has its four spots.
  - The PS1 exe is one sector bigger: 819,200 B.
- **Checked in game on g11_test (disc 20:38, exe 20:39) [V]:** the face state was read from VRAM dumps against the
  build files.
  - The tour part "Round 2 (sleeps, care)": all seven sleeps closed at their end, open in the next entry.
  - KURA, TSUM, KERA, SABR: open, then half, then closed, then open again at the next slot (both storage kinds).
  - A real night with Candlemon: closed through the night and at the sleep menu, open after "Go to sleep".
  - On the older build with the same eye code: Dodomon's replay, next / previous slot and stop all reopen the eyes,
    and WarGreymon comes back open.
  - Sheets in work/out/eyes_20261118/sheets/: in-game ingame_*_b2039.png; faces_*.png are renders of the build files,
    not game footage.
- **Untested:** the PS1 disc in an emulator (same source as the native build); an added species asleep as an NPC;
  battles and the tournament (they go through the same startAnimation path).
- **Log and backups:** work/out/eyes_20261118/notes_i.md and backup/.
- **g11_play rebuilt 2026-11-18 [V, me]:**
  - Backup of the 19:27 build: out/g11_play_backup_20261118b/ (bin, cue, diff, exe, both cards). The user's
    card1.mcd was unchanged (md5 af6dd70e). out/g11_play_backup_20261118/ holds the build before that.
  - g3_build: 20:44:13-20:46:48, problems 0, the G15 line for 26 types. The patch differs from g11_test's only in
    the egg chance. Log out/g11_play_build_20261118b.log.
  - Native: 6 files compiled, 0 failed, 1 warning; exe 20:47:19. Log out/g11_play_native_20261118b.log.
  - Save check on a copy of the cards (savecheck/, savecheck_eyes_sheet.png): the tour "Round 2 (sleeps, care)"
    from VBlank 1150. VRAM showed TRIC closed at 1415, GOMA closed at 1872, CAND closed at 2826 and GOMA open
    at 2950, the same as on g11_test. Esc gave WarGreymon back with 0 differences.

### 30.116 anim_gif.py: an animation as a GIF, without the game (2026-11-18) [me]

- **The user (2026-11-18):** "if would be nice if we had an easy way for you to just show me a gif of the walking
  animation the digimon model applied righ here in vscode. No need to use an actual save".
- **The tool:** `py -3.11 -P -E work/tools/anim_gif.py STEM CLIP [CLIP ...] [-o out.gif] [--cycles N] [--size PX]
  [--views YAW:PITCH,...] [--species-dir DIR]`. The default output is work/out/gifs/<STEM>_<clips>.gif. Open it in
  VS Code and it plays.
  - A clip is a name (idle walk slow run sleep praise bidle stun bwalk_low bwalk block hit_front hit_back victory
    faint getup), a slot (0x02), or `label=path.frames.json@0x02`. A frames file goes through the builder's
    encoder against the template's slot. Several clips play side by side.
  - It renders the build files in work/out/species, not game footage, and every frame's caption says so with the
    MMD's date.
  - Playback is dw1_anim.play: one tick per game frame at 20 a second (main.c VSync(3)). The slot's own root track
    moves the body, as applyRootMomentum does in game, and loops repeat --cycles times (default 3). One-shots hold
    their last frame for 12 ticks.
  - The camera follows the body, smoothed over a cycle. The floor is a patch of 100-unit checker squares fixed to the
    world, so sliding feet show. Parts under the floor are red.
  - Panels: a 3/4 view from above (35:32) and a side view (90:14).
  - It builds on anim_sheet.py's Model and view and copies its z-buffer render, with the floor as a moving patch.
- **First use:** work/out/gifs/INFE_walk_run_b2035_old.gif and INFE_sleep_b2035_old.gif (renamed from _current once agent J's round went in), Infermon's walks and sleep as
  built on 2026-11-18 20:35, before agent J's rework. A walk or run GIF takes about 30 s at 2 cycles.
- **Also from the user:** Infermon's sleep should draw his legs in and lie on the ground. It was added to agent J's
  job (work/out/infe_walk_20261118/).

### 30.117 Infermon: an insect gait for his walks, a leg-tucked sleep (2026-11-18) [agent J + me]

- **The user (2026-11-18):** "infermons walking animation needs serious work. It looks horrible ... Just copy a real
  6 legged animal movement"; then "the sleep animation for infermon is also a bit mid. I[t] should retract his legs
  and lay on the ground".
- **What the old walks were:** not Kuwagamon's walks retargeted (as PLAN first said). standard_moveset sent
  0x02 / 0x03 / 0x04 / 0x23 / 0x24 / 0x1B to the glTF's run clip br01, repeated 2-3 times a loop. Four of the six
  feet never came within 6 units of the floor.
- **How he moves in game [decomp]:** the speed comes only from the slot's root track (anim.c applyRootMomentum). In
  battle the sideways part is dropped for 0x23 / 0x24. 0x21 is the idle, and 0x1B (the treadmill) plays in place.
- **Legs** (+x is his left): LF 11-14, RF 20-23, LM 6-10, RM 15-19, LH 24-27, RH 28-31. Tripod A is LF + RM + LH,
  tripod B is RF + LM + RH. The speeds are unchanged (20 / 18 / 45 units a tick).

  | Slot | Gait | Cycle | Duty | Stance sweep / stride |
  |---|---|---|---|---|
  | 0x02 walk (also 0x23, 0x1B) | alternating tripod | 10 ticks | 0.6 | 120 / 200 |
  | 0x04 run (also 0x24) | tripod, body 18 lower, a slight lean | 8 ticks | 0.5 | 180 / 360 |
  | 0x03 weak walk | back-to-front wave {LH,RF} -> {LM,RH} -> {LF,RM}, body low, head down | 12 ticks | 2/3 | 144 / 216 |

  - 0x03 is the sleepy, tired, injured or sick walk, and only 10 % slower than the walk, so a slower tripod would
    look the same. The ripple reads as weary.
  - Stance feet move back at exactly the root speed: a planted foot slips at most 1.8 / 2.7 / 1.0 units a stance.
    In game he travels 599 / 648 / 1080 units in 3 cycles [V].
  - The body stays level with a small bob, sway and roll. The neck counter-turns so the mask stays steady.
- **Sleep 0x09** (45 frames):
  - Ticks 3-20: the body comes down on planted, bending legs.
  - From tick 10: the legs fold in, hind, then middle, then front, knees up, pads beside the belly.
  - A small sag, then still from tick 36; the game fades from 40. The eyes close on tick 23 as before (G15).
  - Feet end 211 from the body centre (371 before). Nothing goes under the floor, and he is never fully off his feet
    before the belly lands.
- **Checker:** sink 3.9 / 3.8 / 3.8 -> 0 on walk, weak walk and run; foot slide 106 / 102 / 81 -> 21 / 34 / 12; the
  sleep's sink 1.6 -> 0.02, slide 64 -> 22. Drift is 0 and the loops close. The "still head" minors are the checker
  reading bone 32 (his body capsule) as his head, so they're verdicts, not faults.
- **Files:**
  - New tool work/tools/glb_round3_fixes.py; new frames files work/species/infe_walk / infe_slow_walk / infe_run /
    infe_sleep_tuck (.frames.json).
  - species.json INFE slot_frames for 0x02 0x03 0x04 0x09 0x1B 0x23 0x24, plus a "_slot_frames_round3" note.
  - anim_review.json: a new part "Round 3 (Infermon)".
  - dw1_new_species.slot_frames_blob honours an optional "tol" in a frames file (the encoder precision; at the
    default the error added up along his four-joint legs). Only files that carry "tol" are affected.
  - INFE.MMD 292,868 -> 284,704 (budget 393,216); the eye frames moved to follow the new sleep data.
- **Re-apply:** run `py -3.11 -P -E work/tools/glb_round3_fixes.py work/out/species/INFE work/species`, splice the
  seven slots, then `species_eyes.py apply INFE`, `vpet_sprites.py apply INFE` and `species_eyes.py check`.
  - The tool regenerates its files byte-identically.
  - A full rebuild through species.json gives the same slots. The sleep carries an explicit zero root track,
    otherwise it would take Kuwagamon's moving sleep root.
- **In game [V], g11_test disc 21:55:11 / exe 21:55:57:**
  - The Anims tour "Round 3 (Infermon)" plays all six slots with 0 differences after.
  - As the partner following the Tamer, he played 0x03 (sleepy save), then 0x04 when the Tamer got far.
- **Untested:** a real battle (0x24 entry, 0x23 low HP), the treadmill, the field walk 0x02 in real following, and
  the real bedtime scene.
- **Pictures:**
  - In-game sheets: work/out/infe_walk_20261118/sheets/INFE_ingame_*_exe2155.png.
  - Render sheets with foot trails and gait diagrams: sheets/INFE_*_old_vs_new.png.
  - Before / after GIFs: work/out/gifs/INFE_{walk,run,slow,sleep}_compare.gif.
  - Log: notes_j.md.
- **anim_gif.py, changed by me:**
  - `--compare DIR` plays each clip as "before" (DIR/<STEM>, e.g. this round's backup/out_species) and "now",
    with each panel's build date.
  - Loops repeat to the GIF's length, so loops of different lengths keep moving (agent J's suggestion).
- **g11_play rebuilt 2026-11-18 [V, me]** (the user, after the GIFs: "looks fucking awesome bro"):
  - Backup of the 20:46 build: out/g11_play_backup_20261118c/. The user's card1.mcd changed today at 21:19 (they
    played; md5 9d4f0a91) and is in it.
  - g3_build 22:03:39-22:06:02, problems 0. The patch differs from g11_test's only in the egg chance. Native: 5 files
    compiled, 0 failed, 1 warning; exe 22:06:28; anim review 126 slots in 5 parts.
  - Save check on a copy of the 21:19 cards (the partner on that save is Infermon): the tour "Round 3 (Infermon)"
    from VBlank 1100. Distances 599 / 1080 / 648 / 1080 from the spot, sleep 0. Infermon was the partner again
    after, with 0 differences.
  - The play spot on this save is behind the hospital roof from the camera, so the window shots show little. The
    Anims page picks a spot in front of the Tamer and doesn't check for scenery.
- **anim_gif.py, more options (2026-11-18, for the user's "I wanna see all his stationary animations" of Seraphimon):**
  `--grid N` puts one view per clip, N clips a row; `--fit each` zooms every panel on its own clip; `--title TEXT`.
  - Seraphimon's GIFs (build 11-16 18:28): work/out/gifs/SERA_field_care.gif (18 slots), SERA_battle.gif (8),
    SERA_techs.gif (8).
  - Measured on the same build: 0x1D doesn't move at all; 0x0E-0x12 and 0x17 barely move (51 units, mostly the
    wings); the battle idle 0x21 barely moves (26).
  - Under the floor: hit front / back 230 / 212 (as the audit found), 0x15 166, toilet 0x0A 130, sleep 71.
  - 0x15 and 0x1C start 698 / 789 away from his idle pose.
  - He is a Mega Cup opponent only, so in play only the battle slots and techs show.

### 30.118 Seraphimon: three field slots redone, a healing finisher (2026-11-18) [agent K + me]

- **The user (2026-11-18), after work/out/gifs/SERA_field_care.gif:**
  - "2 looks like he is jerking off, 6 looks like the sprite is breaking 12 is breaking, rest are good".
  - "0x1C should be utilized in his ult animation imo. he jumps up and flashes, and heals himself fully both hp and
    mp". Asked whether it should still hit: "why would he hit himself with his ult? He hsould just heal lol".
- **The slots:** all three were Angemon's, retargeted onto his heavier body. New frames files come from
  work/tools/dw1_sera_fixes.py.
  - 0x05 happy: Angemon's staff twirl with no staff, so a hand sawed before his hips. Now a cheer: fists up by his
    head, wings beating twice, a light bounce (49 ticks).
  - 0x0A toilet: the body sank 130, the cloth went through the floor and the wings tangled. Now a squat with hands
    on knees and wings still (41).
  - 0x15: Angemon's get-up from face down, 166 under and a 773 pop. Now a kneel and a spring back into the idle (39).
  - The checker rates all three "ok". 0x28 / 0x29 are still flagged, as before.
- **The finisher, G16** (work/tools/g16_heal_finisher_patch_sources.py; g3_build runs it when a species has
  "finisher_heal"; the type table holds only 208):
  - In the arena, his finisher is stats.base.moves[3] = Hand of Fate 0x52, slot 0x35. STD_tickEnemyAI fires it when
    he is free and his gauge is full; the gauge target is 3000 minus his speed.
  - For his finisher the effect script is skipped, so no shot and no damage. On frame 27 of 0x35, the top of the
    jump, the hook runs:
    - fadeFromWhite (12 frames);
    - the healing items' sparkles;
    - green +HP / +MP numbers;
    - HP and MP set to max.
  - The logic is in src/main/btl.c, with one call each from the arena, field battle and Battle Mode. The arena
    overlay grew 48 B and still fits (185,876 of 186,368).
  - Slot 0x35, 71 ticks: from the battle stance, a crouch, a spring up on 0x1C played backwards at 0.4 of its
    height (about 260 up; at 0.7 the camera lost his upper body), the hover with the flash and his cry, then down
    on 0x1C and back to the stance.
  - Shared tools, opt-in: dw1_new_species.py takes a "sound_frames" list in a frames file; test_hooks_game.c gains
    DW1_STD_LOG, DW1_STD_FINISHER, DW1_STD_FINISHER_PARTNER and DW1_ITEM_AT (test only).
- **In game [V]** (g11_test disc 23:00:52 / exe 23:02:19, Mega Cup against him, the 11-16 save):
  - The heal: HP 6122 -> 6820/6820, MP 8605 -> 8920/8920. WarGreymon stays at 8507 / 9587.
  - In an untouched match he used it once on his own, at HP 129, and went back to full.
  - Angemon's Hand of Fate still hit for 1685, with no heal.
  - The F1 Anims part "Seraphimon" plays 0x05 / 0x0A / 0x15 / 0x35.
  - Sheets: work/out/sera_20261118/sheets/. GIFs: work/out/gifs/SERA_field_fix_20261118.gif,
    SERA_ult_heal_20261118.gif (renders) and SERA_ingame_ult_heal_g11test_exe2302.gif (footage).
- **Follow-up checks:**
  - "[gpu] DrawOTag: more than 0x100000 packets, list loops? Stopped." prints at the arena's exit after any lost
    match, also with no heal (runs/fu_timeout_noheal), and not after a won one. So it is not G16. Whether retail
    or the native port causes it is not traced (PLAN).
  - The 20 "division by zero" lines are retail: tickHealingParticles' `512 / (i * 13 / 4)` with i = 0. A Small
    Recovery used in the field prints the same (runs/fu_item_field). 20 is the host's log limit.
  - Three native runs started at once loaded the wrong screen and crashed, so run them one at a time.
- **Gameplay note:** a time-up decision counts damage from current HP, so a late full heal can win him the decision.
  The user kept it.
- **Size:** SERA.MMD 163,510 -> 180,174 (budget 524,288).
- **Re-apply:** run `py -3.11 -P -E work/tools/dw1_sera_fixes.py work/out/species/SERA work/species`, splice 0x05 /
  0x0A / 0x15 / 0x35, run `vpet_sprites.py apply ... SERA`, then build. A full rebuild takes them from species.json.
- **Log:** work/out/sera_20261118/notes_k.md, with backups in backup/.

### 30.119 Diaboromon: eat, sleep, brains, curling throw; no Dynamite Kick; Ice Statue without the spin (2026-11-18) [agent L + me]

- **The user (2026-11-18), after work/out/gifs/DIAB_*.gif:**
  - "eatingg doesnt look like eating, sleep should put him hands under his head to make it comfy and turn his head
    :), brians looks weird, 0x1d is just him gliding around?"
  - "dynamite kick looks bad but then again, i dont think he should be able to kick. So remove the move from his
    set. ice statue spin looks goofy."
- **Slots** (new tool work/tools/diab_care_anims.py; frames files work/species/diab_eat_bites, diab_sleep_pillow,
  diab_brains_chin, diab_curl_throw, diab_ice_statue, diax_ice_statue):
  - **0x08 eat (51):** he leans in to the food in the Tamer's hand; the game removes it on animFrame 11. Chomps on
    ticks 21 (the sound cue) and 30, head-and-neck chews (no jaw bone), a swallow, then the idle.
  - **0x09 sleep (46):** down onto his belly, claws crossed under his chin, head on them turned 36 degrees and
    tipped 24 onto its cheek. Still from tick 34; the fade starts at 41. The old one slid him 130 back.
  - **0x16 brains (35):** a claw to the chin, three nods, two taps, idle at both ends (trn_brain.c restarts it
    every 35 ticks).
    - Why it looked weird: SkullGreymon's arm tuck put his long right arm behind his back, claws backwards.
  - **0x1D curling throw (71, root track kept):** kar.c draws the stone at his root - 80 x and doesn't move him
    itself. He starts on the 0x1C aim pose, crouches, coils (tick 29), lunges (36-40), slides pushing the stone,
    releases on 45 and ends on the idle at his start.
  - **Ice Statue:** the model's cast without the body spin (crouch, gather, thrust), strike and sound unchanged.
    DIAB slot 0x36 (was 0x37) and the boss DIAX's 0x2E (from his 1.5x build).
- **Dynamite Kick (tech 0x30) removed:**
  - From DIAB's list in work/species/g4_proposal.json (and G4_DESIGN.md), which also sets the game's per-type move
    list. Later techs move down one slot: Muscle Charge 0x35 -> 0x34, Ice Statue 0x37 -> 0x36, Dark Shot 0x3B -> 0x3A.
  - DIAX's list too (safe: his Data Arena record uses 0x2E-0x30).
  - Save guard in g6_patch_sources.py: on load, an equipped slot that no longer names a tech is cleared and the
    finisher picked again. It does nothing to valid saves. A learned Dynamite Kick is greyed out on the chart.
  - The user's cards have no DIAB.
- **Checker:** DIAB ok/minor/FLAG 25/24/4 -> 29/22/2 (0x09 and 0x1D off FLAG); DIAX 27/22/3 -> 28/21/3.
- **Sizes:** DIAB.MMD 197,470 -> 197,400, DIAX 199,208 -> 194,304 (budget 262,144). One unused trailing slot each,
  a copy of Dark Shot.
- **In game [V]** (g11_test disc 23:18:11 / exe 23:19:03):
  - The F1 Anims part "Diaboromon" plays all six.
  - Real eat (Meat put in the Tamer's hand by a test hook) and real sleep.
  - Pictures: work/out/diab_20261118/ingame/ (png and gif, 3/4 and side). Renders:
    work/out/gifs/DIAB_{eat,sleep,brains,curl_throw}_before_after.gif, DIAB_ice_statue_{before,after}.gif,
    DIAX_ice_statue_before_after.gif.
- **Untested:** the curling minigame itself, brains training at the gym, Ice Statue's effect lining up in a real
  battle (the boss fight too), and the load guard on a real old-numbering save (none exists).
- **Re-apply:** see work/out/diab_20261118/notes_l.md (diab_care_anims.py, then the splices, then vpet_sprites).
  A rebuild from species.json reproduces every changed slot byte for byte. (Corrected 2026-11-19, §30.128: not the
  whole MMD. The tech-slot shift and 0x07's cry frame exist only in the splices, so DIAB / DIAX are spliced, not
  rebuilt.)

### 30.120 The review of the other 22 added species, and the user's verdicts (2026-11-19) [me]

- **The GIFs:** work/out/gifs/review_20261118/ (make_review.py; per species 1_field_care, 2_battle, 3_techs with
  numbered panels), renders of the 11-18 20:35 builds. Megas TRIC SABR WARG INFE MGRU MAGN, Champions FLAM RAID KIWI
  APEM DOLP, Rookies VEEM GAZI GIZA GOMA CAND FLOR CRAB TAPI DEMI MUSH KERA. Shown group by group; the user named the
  bad ones by number.
- **The user (2026-11-19):**
  - Megas: SaberLeomon "ha open eyes when sleeping. 4 hit front he is gliding back to much in the end for no reason.
    looks weird. faint animation also eyes open. Howling blaster looks very underwealming. the rest is good." His
    sleep eyes do close in game (G15, §30.115); only the GIF lacked the eye swap.
  - Champions: Flamedramon's get-up "very bad, should be like wargraymon"; Flamedramon's and Apemon's faints glide.
    The rest good.
  - Rookies: Gomamon "doesnt have a mouth. its just closed all the time. looks a bit uncanny"; Gizamon's hit front
    broken; Gazimon's hit front, hit back and faint broken; Veemon's Heat Laser odd ("why is he shaking his ass?") and
    his hits broken; Tapirmon's hits broken, faint eyes open, a glide in his techs; DemiDevimon's hit front broken;
    Keramon's hits move no torso or head; Crabmon: "honestly, just remove crabmon entirely". The rest good.
  - And on all of them: "the mouths of all models are very stiff".
- **Who took what** (logs in work/out/<topic>_20261119/, one shared BUILD_LOCK, g11_test only): M jaws (§30.121), N
  painted mouths (§30.122), O SaberLeomon and the faint eyes (§30.123), P faint glides, Flamedramon's get-up, Gazimon
  / Gizamon (§30.124), Q the other Rookies (§30.125), R Crabmon (§30.126), S and U the falls (§30.127), T the
  builder's leftovers and the rebuild (§30.128).
- **Approved during the day:** "Jaws look good"; Gomamon's painted frames "looks good"; the Gomamon / Mushroomon GIFs
  "looks good on both!"; Floramon, Candlemon, Apemon "rest is good"; DemiDevimon's second design "Use the split grin";
  the falls "looks great".
- **Seraphimon and Diaboromon (§30.118-30.119):** the user on Diaboromon's 11-18 fixes: "Good to go". Both are
  approved and go into g11_play with the next rebuild.
- **Status:** everything in §30.121-30.128 is on g11_test only. g11_play has not been rebuilt today.

### 30.121 Jaws that move: a mouth pass for the 15 jawed species (2026-11-19) [agent M + me]

- **The user (2026-11-19):** "the mouths of all models are very stiff." After the GIFs: "Jaws look good".
- **The jaws [V, close-up renders with the jaw turned through a range, tools/jaw_open_sheet.py]:** VEEM TRIC MGRU MAGN
  FLAM DOLP RAID KIWI TAPI KERA (the lip) INFE GAZI GIZA SABR, and WARG's helmet b21 over his lower face b22 (lifting
  it opens the mouth; kept modest). Every jaw opens about its own local X, so one channel (rx) carries it.
  - The survey (survey/jaw_scan.py: each head's child bones and their turn per slot; jaw_sheet_a-c.png) guessed the
    head wrong for GAZI (jaw b2 on b1), GIZA (b18 on b17) and SABR (b3 on b23).
  - CRAB's mouth floor (b23, a sibling of the face b22) works through a sibling mode, but was dropped with Crabmon
    (§30.126).
- **Why they were stiff or wrong:** of the retail templates only Agumon, Gabumon, Betamon, Tyrannomon and Megadramon
  have a hinge jaw (tools/tmpl_jaws.py). The retarget moved the new jaws as some other template bone: Tapirmon's spun
  369 degrees in a hit and went to -86 in his sleep, Kiwimon's beak closed 41 past shut in the toilet,
  MetalGarurumon's sleep opened it 74. So only species with "template_jaw" (VEEM with Agumon's jaw, MAGN with
  Megadramon's) keep a template slot's jaw turn; everywhere else the pass ignores it.
- **The mechanism: new work/tools/species_mouth.py**, run by dw1_new_species.py --mouth (build_species_batch.py passes
  species.json "mouth"):
  - Each slot's final frames get the jaw's rx = shut + wide x opening, with ry / rz held at the idle's.
  - The opening curve comes from the slot's class (eat, cheer, hit, sleep ...: the header of species_mouth.py), its
    sound cues and its own jaw motion. A DW2 / glTF clip's opening counts from shut, a frames file's from its first
    frame, and may go to 2 x wide (MetalGarurumon's and Triceramon's casts open 78 degrees in DW2).
  - Curves are simplified (Douglas-Peucker, 0.03 of wide), so each corner costs one 6-byte key.
  - Slots that played identical frames before the pass get one class, so shared animations stay shared. Without that,
    Veemon grew 2.7 KB and Raidramon's tolerance went x4 -> x5.
  - A faint's last 3 ticks ease to exactly the get-up's start (SLACK 0.3).
  - Shut / wide per species: species.json "mouth" (tools/mouth_cfg.py, mouth_table.txt). After the first GIFs: TRIC
    -150 / 560 (his palate showed at -50), GAZI -140 / 580.
- **Also changed:** dw1_new_species.py (--mouth, --slot-tol), species_slot_splice.py, anim_gif.py --focus BONE / mouth
  / jaw[:R] (a close-up on the jaw), and dw1_mgru_hits.py SHOVE now also for MGRU and RAID (agent O's no-glide hits,
  §30.123: 0x28 240 back by tick 10, 0x29 340 forward by tick 11, where Garurumon's 460 / 700 glided to the end).
- **Checks [V]:**
  - A rebuild with no changes reproduces every live MMD (KERA and INFE in blob order only).
  - tools/cmp_nonjaw.py: against the backups only the jaw differs, apart from the slots other agents changed.
  - Faint -> get-up seam 0.0 where P's files are; the others kept the builder's own get-up pop (TRIC 28 ... MAGN 78),
    fixed later by T (§30.128).
- **Sizes (all 15 rebuilt 17:49-17:51):** no max_mmd raised, no slot_tol used; every PS1-budget species still fits
  100,352 at its old step or a finer one. VEEM 100,190 -> 98,122 (x6 -> x5: Q's frames freed room), GAZI 97,762 ->
  96,058, FLAM 97,854 -> 100,078 (the fullest). Later builds changed these (§30.128).
- **Builds:** g11_test at 17:09-17:16: the first g3_build failed ("APEM.MMD does not read back": agent P spliced APEM
  during it), the second gave disc 17:14:55, exe 17:16:11. Round 2: disc 17:53:45, exe 17:54:33, problems 0, 0
  warnings.
- **In game [V]** (hidden runs on copies of the 11-16 save): Dolphmon's mouth opens and shuts on the chews of a real
  meal (Meat poked into the Tamer's hand; ingame/DOLP_eat_ingame_g11test_exe1716.png); Veemon and Keramon eat and
  sleep; Gazimon refused the Meat (his 0x0D); Mega Cup matches against MetalGarurumon, Magnadramon and SaberLeomon
  played every slot with no crash.
- **Incident:** at 17:47 M's chain deleted N's BUILD_LOCK (its rm ran after a failed lock test); re-created at once.
  Builds since go through work/out/mouth_20261119/locked.sh (noclobber; removes only its own lock).
- **GIFs (renders):** work/out/mouth_20261119/gifs/<STEM>_mouth.gif (close-up: eat, happy, scold, victory, hit, sleep,
  idle, first and last tech), MGRU_hits.gif, RAID_hits.gif; 214 MB. make_mouth_gifs.py remakes them.
- **Log:** work/out/mouth_20261119/notes_m.md. Backups: backup_tools/ there and
  work/out/backup_species_20261119_mouth/.

### 30.122 Painted mouths for the jawless six: G17; the split jaw rejected (2026-11-19) [agent N + me]

- **The user (2026-11-19):** "gomamon doesnt have a mouth. its just closed all the time. looks a bit uncanny." On the
  split-jaw prototype: "gomamon looks absolutely cursed". On the painted frames: "looks good"; the Gomamon /
  Mushroomon GIFs: "looks good on both!"; the stills of the next four: "demimon mouth doesnt work, teeth looks odd.
  rest is good". DemiDevimon's second design: "Use the split grin".
- **The faces [V]:** APEM GOMA CAND FLOR DEMI MUSH have only a mouth painted in the face texture
  (survey/face_<STEM>.png). Retail paints mouths the same way, with MoveImage frames by anim op 0x3 in every animation
  (Koromon, Tsunomon, Patamon, Palmon ...). Of the templates, Palmon (FLOR, MUSH) has closed / open frames and Patamon
  (DEMI) five; Ogremon, Biyomon and Penguinmon swap only the eyes.
- **(a) A split mesh on Gomamon, rejected:** tools/jaw_split.py cut the face along the painted smile and a hinge plane
  into a new jaw object on a new bone 14, with caps and fangs (MMD +3,582).
  - Why it read as cursed (N's view): the whole lower face dropped as one rigid slab on a cartoon face with no jaw
    line (a ventriloquist's dummy); it was open at rest, so a pink band split muzzle from chin; there were side seams
    past the mouth corners; and the opening was a flat wedge, not the round drawn mouth of his art.
  - Lesson: a geometric jaw only where the model has a snout and a jaw line (M's species); painted faces get painted
    mouths.
- **(b) Painted frames: G17, new work/tools/g17_mouth_frames_patch_sources.py**, run by g3_build after G15 when
  species.json has "mouth_frames":
  - startAnimation, any slot of an added type with mouth data: copies the slot's start frame onto the face rect
    (MoveImage), from the entity's own texture position, so NPC copies work too.
  - tickAnimation: a per-slot event list (u16: frame | frame id << 12) is scanned for the current animFrame, so loops
    replay with no extra state.
  - Why C and not retail's ops: g3_build strips every texmove op of the added species, a re-splice would lose them,
    and several MMDs have under 2.3 KB left (G15's reasons).
  - The first try kept the frame in a static global. The PS1 link discards anim.c's .sbss, so P's 17:20 build failed;
    fixed with no global.
  - It refuses frames changed since they were recorded (crc), and a build JSON without the record when species.json
    asks for one.
- **Tools:** new work/tools/mouth_frames_paint.py (the painters for GOMA MUSH CAND APEM FLOR, ported from the
  prototypes with identical output [V]) and work/tools/species_mouth_frames.py apply / check / plan (frames into free
  texels, the default face, palette entries, the record with crc, the schedule). build_species_batch.py runs it after
  species_eyes and before vpet_sprites, and vpet_sprites keeps off its rects.
- **Timing:** "profile", the same rules for all (closed in sleep and toilet; sad in scold, unhappy and sick; flaps on
  laughs and voice cues; eat snaps shut on each bite; a cry on hits; slack in the faint), or "retail" (MUSH: Palmon's
  own ops, re-timed where slot lengths differ).
- **Per species** (frames in the TIM's free texels, MMDs untouched, V-pet spots unchanged, species_eyes check ok [V]):
  - GOMA: default open (his grin); open / half / closed / sad, 4 x 20 x 26; 4 entries of palette row 4 repainted (no
    texel outside the face uses them [V]).
  - MUSH: default closed; 3 frames 24 x 18; retail timing.
  - CAND: default open; 3 x 40 x 23. His face is sampled by palette rows 2 and 0, which is allowed when every changed
    texel shows alike in both.
  - FLOR: default closed; the rect cut to 16 x 9; four pale entries of row 1 became the mouth's reds.
  - APEM: default closed (his grimace); half and open are a roar in row 4's own dark red.
  - DEMI: the first design (upper teeth over a dark mouth) rejected. The v2 split grin (the upper teeth stay, a
    lens-shaped dark red mouth with a tongue, a flipped lower row of teeth drops; stills/DEMI_tex_frames_v2.png) is
    approved. N did not port it; it is in agent T's last round (§30.128).
- **Builds (g11_test under the lock, problems 0 each):** build 1 17:24-17:28 (GOMA, MUSH), build 3 17:41-17:44, build
  4 17:46-17:49 (G17 for 5 types: 16 frames, 116 slot entries, 464 events). The PS1 exe went 819,200 (11-18) ->
  821,248 -> 823,296 B, +2 sectors (G17's tables about 1.8 KB, its code about 0.5 KB).
- **In game [V]** (the face rect read from VRAM per tick, tools/mouth_vram.py): across the five species the idle, eat
  chomps, sleep (closed, with G15's eyes), happy, scold, hits, faint and techs showed the planned frames, and every
  texel outside the face and eye rects matched the TIM. Picture: stills/GOMA_ingame_b1749.png.
- **Re-apply** after anything that rewrites a TIM (or species_eyes apply alone): `python -P -E
  work/tools/species_mouth_frames.py apply work/out/species work/species/species.json STEM`, then vpet_sprites apply.
  species_eyes doesn't know the mouth rects, so the mouth apply goes after it, as in the batch.
- **Files:** work/out/mouth_jawless_20261119/notes_n.md, proto/, stills/, gifs/ (GOMA_jaw_before_after.gif, GOMA_tex /
  MUSH_tex_before_after.gif; 21 MB). Backups: work/out/backup_species_20261119_mouth_tex/.

### 30.123 SaberLeomon: hits without the glide, a new Howling Blaster; the eyes close in the faint (2026-11-19) [agent O + me]

- **The user (2026-11-19):** "saberleomon ha open eyes when sleeping. 4 hit front he is gliding back to much in the
  end for no reason. looks weird. faint animation also eyes open. Howling blaster looks very underwealming. the rest
  is good."
- **Sleep eyes:** they already close in game (G15). The GIF had no eye frames because anim_gif drew none. New
  work/tools/anim_eyes.py, called from anim_gif.py (2 lines), paints the G15 frames on their ticks.
  ANIM_EYES_RULES="DIR=none|sleep|sleep,faint;..." renders an older eye code for before / after GIFs.
- **Faint eyes, for all 26 types with "sleep_eyes":**
  - species_eyes.faint_ticks finds the face (the centroid of the vertices that sample a face rect) and follows its
    height through 0x2B: half-closed a quarter of the way down, shut within 10 % of rest. So the timing is measured
    per faint, not fixed.
  - G15: DW12_EYE_TYPES[n][6] (half and shut ticks for the faint added); the tick hook runs for 0x2B too. The eyes
    stay shut until the next startAnimation (the get-up).
  - g15 computes the timing at build time, so no species dir changed for it.
  - The first build failed: g3_build runs the patch scripts in an isolated Python with no numpy, so faint_ticks was
    rewritten stdlib-only.
- **Hits 0x28 / 0x29:** Garurumon's knock-back root kept going 200-300 units after the body had settled (0x29: -16 a
  tick to -700 at t40, with the feet planted). dw1_mgru_hits.py SHOVE: 0x28 240 back by tick 10, 0x29 340 forward by
  tick 11, then still; JAW: bone 3 opens 24 degrees on the impact. MGRU / RAID had the same root byte for byte; M
  added them (§30.121). SABR 0x28 later became a fall (§30.127); 0x29 keeps the shove.
- **Howling Blaster 0x3A: new work/tools/sabr_howling.py** -> work/species/sabr_howling_blaster.frames.json (tol 36 /
  6). Garurumon's 0x39 timing is kept (49 frames, cues on 3 and 21; EFE block 64 sounds on 21 and puffs breath at bone
  4 from 21 to 41): an inhale, the jaw wide from 21, a thrust spread over ticks 16-24 (18-20 popped in the checker),
  the blast pose held to 40. Checker 0x3A FLAG -> ok.
- **Size:** SABR.MMD 98,500 -> 99,320 (of 100,352); TIM unchanged.
- **In game [V]** (M's g11_test 17:16 and R's 17:20; face states from VRAM): the faint goes half, then closed, held
  past the slot's end, open at the next slot; the sleep is unchanged; Tapirmon's faint too. In a Mega Cup he faints
  and stays closed through WarGreymon's victory. F1 Anims: 0x28 ends 239 from its spot, 0x29 339, 0x3A 0.
- **Not reached:** a whole Howling Blaster in a real fight. WarGreymon's hit cancels it 18 VBlanks in, as retail does.
- **Open:** no verdict from the user on the new Howling Blaster yet. The enemy's eye frames stored in his model file
  (LoadImage from the loaded MMD) were checked on the native port only, not on PS1.
- **GIFs (renders):** work/out/sabr_20261119/gifs/: SABR_hits_before_now, SABR_howling_blaster_before_now (+ _head),
  SABR_sleep_faint_eyes_before_now, VEEM / CAND / TAPI / KURA _faint_eyes_before_now.
- **Log:** work/out/sabr_20261119/notes_o.md. Backup: work/out/backup_species_20261119_sabr/.

### 30.124 Faints without the slide; Flamedramon's get-up from WarGreymon's; Gazimon's and Gizamon's hits and faint (2026-11-19) [agent P + me]

- **The user (2026-11-19):** Flamedramon's get-up "very bad, should be like wargraymon"; Flamedramon's and Apemon's
  faints glide; Gazimon's hit front, hit back and faint and Gizamon's hit front broken.
- **Why the faints glide [V]:** the "fall:22" body motion is DW2's knock-down, timed to the template's drop, but the
  root is the template's own, tick for tick. FLAM (Tyrannomon's root) travels 230 over t0-22 while he is down from
  t12: 130 units slid lying down. APEM (Ogremon's) slides 113 after landing. The templates' roots went the way their
  own bodies fell, but DW2's knock-down puts these on their backs, so they flew toward the hitter. FLAM's get-up also
  kept Tyrannomon's root: his feet travelled about 325 back along the floor.
- **The fix (new work/tools/getup_faint_fixes.py: audit / faint / getup / keep / collapse):** knock-back only while
  falling, from take-off to the landing tick, then still; always backward (+z, away from the hitter); the template's
  distance, capped at 0.45 x the stance height (FLAM 190, APEM 167, GIZA 100, VEEM 121, SERA 79). 0 for the glTF
  species whose faint is a collapse on the spot (DIAB, DIAX, INFE: the template's root slid them 105-148 after they
  were down).
- **Flamedramon's get-up:** WarGreymon's 0x2C carried over (30 ticks: sit up, legs up, kip forward onto the feet; no
  flip), from the faint's last pose, feet planted from t14. It is also slot 0x15 (the template shares one get-up).
- **Gazimon / Gizamon:** hit recoils from new work/tools/hit_recoils.py (tip back about the hind toes, or forward
  about the front toes, with a short shove), later replaced by S's falls except GIZA 0x29 (§30.127). gazi_faint is a
  collapse onto his side and gazi_getup the same played back; giza_faint changes only the root; giza_getup is eased
  from the faint and set on its floor (the builder had started DW2's get-up 76 above it).
- **Also spliced:** SERA 0x2B / 0x2C, DIAB and DIAX 0x2B (no slide). INFE's and VEEM's files went in with later
  rebuilds.
- **Seen, not changed:** the builder's get-ups start 14-78 above the faint's last pose (GIZA 78, MAGN 78, KIWI 50,
  GOMA 48, RAID 43 ...). P fixed it where P made a get-up file; T fixed the rest (§30.128).
- **Audit [V]:** the table of all 24 is in notes_p.md (landing tick, root and floor slide after it, the get-up's start
  pop). After the fix the root after landing is 0-1 for FLAM APEM GIZA VEEM SERA DIAB DIAX INFE GAZI.
- **Sizes:** APEM 98,824 -> 98,678, SERA 180,174 -> 179,744, DIAB 197,400 -> 197,238, DIAX 194,304 -> 194,134. FLAM,
  GAZI and GIZA went in with M's rebuild (FLAM 100,078 of 100,352 at x4; GAZI x2.5 -> x1.5).
- **In game [V]** (N's g11_test 17:27 / 17:28, F1 Anims): APEM 0x2B ends 166 from its spot (the knock-back), 0x2C 24;
  DIAB / DIAX 0x2B 0; SERA 0x2B 78. Sheets:
  work/out/getup_20261119/ingame_{APEM,SERA,DIAB}_faint_getup_g11test_disc1727_exe1728.png.
- **Incident:** P's first APEM splice (16:59:54) rewrote APEM.MMD during O's lock, and O's g3_build failed its
  read-back. P's splices since were done under the lock.
- **Files:** frames files in work/species/ (flam_faint, flam_getup, apem_faint, apem_getup, gazi_*, giza_*,
  sera_faint_noslide, sera_getup_kept, diab / diax / infe / veem_faint_noslide, veem_getup_kept); GIFs
  work/out/getup_20261119/gifs/; backups work/out/backup_species_20261119_getup/. Log: notes_p.md.

### 30.125 The Rookies: Veemon's Heat Laser, Tapirmon's tech hops, recoils for Veemon, Tapirmon, Keramon, DemiDevimon (2026-11-19) [agent Q + me]

- **The user (2026-11-19):** "veemon heat laser is very odd. he should produce a wide laser covering the map, so why
  is he shaking his ass? veemon hit front and back are brokemn. ... Tapirimon hit fron acnd back broken, ... and he
  glides in almost all techs. demidevimon hit front is broken. keramon hit front and back, hit torso and head are
  competely normal, doesnt rotate at all which looks very odd that they dont fall down like all other digimon in the
  game."
- **What was wrong [V, renders of the 11-18 builds]:**
  - VEEM 0x28 / 0x29: Agumon's knock-downs retargeted: legs 73 / 31 under the floor, the root gliding 380 / 300.
  - VEEM 0x32 Heat Laser: DW2 cast clip 60 turns him round to show his back and back again (the "ass shaking").
  - TAPI 0x28 / 0x29: Elecmon's flip-overs spin him with the smoke legs over his back. TAPI's techs: DW2 cast clips
    that stand still on Elecmon's leaping root, so the feet skate.
  - KERA 0x28 / 0x29 and DEMI 0x28: only the root moved (back and forth along the floor), or Patamon's jerky
    knock-down.
- **Heat Laser's effect [V, EFEDAT.EFE tech 5 disassembled, battle_effect.c / efe.c]:** on frame 21 it reads the
  caster's anchor (Agumon's bone 3 plus an offset) and starts two expanding orange flashes, 35 ticks each: that is the
  "wide laser covering the map". It hits every enemy from about frame 36. The effect frame is the animation frame
  (calibrated on Muscle Charge and Sonic Jab).
- **The new 0x32 (veem_heat_laser):** 41 ticks, Greymon's length for this effect, so the firing pose lasts to the hit
  (Agumon's 31 would recoil 5 ticks before it). Charge t0-9, fire t9-11 (mouth 0.9 wide), held to t34 with a sweep of
  the upper body through the flash and the hit, a recoil, the stance on t40, feet planted. His anchor b3 hangs from
  his left shoulder, so the file turns it with the head; an arm pose would move the flash.
- **Hits:** recoils on the feet from the battle stance, a 0.45 x height shove easing out by tick 9-11, nothing under
  the floor. DEMI's was spliced live (98,126 -> 97,344 B). All were replaced by S's falls (§30.127).
- **Techs as hops:** Tapirmon's 0x2E 0x2F 0x31 0x32 0x33 0x35 and Gizamon's 0x33. Each run of root travel became a
  hop: the template's path kept in the air, the body lifted on a parabola and pitched, the legs tucked; tol 12 / 2 (at
  x1 TAPI went over budget). TAPI's glides of 131-522 units dropped to 0-72; GIZA's 0x33 (350 units in two ticks with
  his feet on the floor) became a hop 95 high.
- **Left:** VEEM 0x31 and GAZI 0x33 (Fire Tower) glide too, but scale bones 20 / 52 %, which a frames file couldn't
  hold then. T added that (§30.128).
- **Tool: new work/tools/rookie_fixes.py** (`py -3.11 -P -E work/tools/rookie_fixes.py work/out/species work/species`,
  plus `giza_techs`). A re-run reproduces every file byte for byte [V].
- **Checks [V]:** species_anim_check: VEEM 0x32 minor (sinks 38, slide 282) -> ok; TAPI's totals 11/27/5 -> 18/21/4.
  VEEM 100,190 -> about 94,850 B before the mouth pass.
- **In game [V]** (N's g11_test 17:27 / 17:28): DemiDevimon's 0x28 on the F1 Anims page, 51 frames, 165 from its spot.
- **Open (Q's list):** retail hits are knock-downs, these were recoils: answered by the falls (§30.127). Seen, not
  Q's: KERA 0x35 FLAG (pops), VEEM 0x2F / 0x35 sinks (T fixed them), GIZA 0x33's own clip sinks 44 at t28, GAZI's
  stance stands 21 under the floor.
- **Files:** work/species/ veem_hit_front / back, veem_heat_laser, tapi_hit_*, tapi_tech_*, kera_recoil_*,
  demi_hit_front, giza_tech_33; GIFs work/out/rookie_fix_20261119/gifs/; backup
  work/out/backup_species_20261119_rookie/. Log: notes_q.md.

### 30.126 Crabmon retired: type 189 a hidden stub, a saved Crabmon loads as Penguinmon (2026-11-19) [agent R + me]

- **The user (2026-11-19), after Crabmon's review GIFs:** "honestly, just remove crabmon entirely."
- **Why a stub and not a deletion:** g3_build numbers species.json's species by list place (181 + index). Dropping
  CRAB (index 8) would renumber 190-210 (KIWI ... KURA), and saves, the cups, the Mega Cup pool, G10 / G11 and the
  test hooks use those numbers.
- **species.json CRAB:** "hidden": true, "retired_to": 57 and a "_retired" note; the rest kept, so the stub still
  builds from work/out/species/CRAB (not rebuilt). Hidden means no test item, no chart box, no cup, no library page,
  and getFreshEvolutionTarget -1.
- **The tree:** g4_proposal.json moves Crabmon from "new" to "retired" and drops him from Tsunomon's list;
  G4_DESIGN.md re-rendered (0 problems). Tsunomon's heavy MP / Defense / Brains band (weight 20-30) now goes to
  Penguinmon by DW1's own rule; no requirement row changed. evo_aim: only Crabmon's 4 rows go; Rookie -> Champion 84
  -> 80 paths, all at 90 %+. Offered instead: every heavy Tsunomon to Gizamon.
- **The load guard (g3_patch_sources.py, "retired species"):** at the top of loadSavegame (main_menu.c), a saved
  partner of type 189 becomes type 57. His equipped techs follow their id into Penguinmon's list (0x21, 0x23 and 0x42
  have none and drop), a lost finisher is picked again, then G6's guards run.
- **Other edits:** anim_review.json (79 entries, 132 slots), make_review.py, library_dws.py (it would KeyError) and
  the four library scripts that named him, regenerated (LIBROOKIE, LIBCHAMPA, LIBCHAMPB, GABUDAY); g3_build.py's
  items.lua (item = 0x47 + k for the k-th non-hidden type: it was already off for Kuramon).
- **Saves [V]:** the user's g11_play cards (copied, read only) and every card copy under work/out hold no Crabmon
  partner, registration or raised flag.
- **Build:** g11_test disc 17:19:00, exe 17:20:16, problems 0, "type 189 retired: a saved partner loads as type 57".
  The chart has 86 boxes (was 87).
- **In game [V]:** the user's save loads as before (Infermon). A crafted save with a type-189 partner (cards_crafted/)
  loads as Penguinmon with the expected tech slots (32 31 30 35). A Tsunomon at weight 25 with MP / Defense / Brains
  highest evolves into Penguinmon in the game's own scene. Sheets: sheet_*_exe1720.png.
- **Open:** the F1 test menu still lists Crabmon ("Evolve into", Anims page). Battle Mode registrations of a Crabmon
  are not converted (they load the stub). The disc still carries CRAB.MMD and his texture.
- **Log:** work/out/crab_removal_20261119/notes_r.md. Backups: work/out/backup_species_20261119_crab/ and backup/
  there.

### 30.127 Hits that fall down like the original, after a bad measurement of mine (2026-11-19) [agents S, U + me]

- **The user (2026-11-19):** "I feel like some of the hit back and front arent really falling down. A clean hit should
  always make the digimon fall, or? That's how it is in the original game."
- **My mistake:** I measured the retail templates with work/out/hits_original_20261119/retail_hit_falls.py. It played
  the slots with `dw1_anim.play(..., keep_root=False)`, which returns bones 1..n-1, and read `fr[b]` as bone b, so
  every bone took its child's values (the stance heights too: Agumon 147 instead of 253). My table showed about half
  the templates flinching, and the user picked "Like the original" on it.
- **Agent S found it [V]:** fixed in place (`fr[b - 1]`) and regenerated retail_hit_falls.txt. 128 of 140 retail types
  tilt over 60 degrees for 4+ ticks in 0x28: almost every template falls. S added the whole mesh's tilt (Kabsch fit)
  and the lowest centroid share, and took the classes from side-view render sheets, because the tilt underrates round
  bodies and raised tails. So "like the original" means falls, which is what the user asked for first.
- **Kept, as their templates:** TRIC (Monochromon rears: a stagger), GIZA 0x29 (Betamon flinches), RAID / SABR / MGRU
  0x29 (Garurumon staggers; they keep O's shove).
- **The falls: new work/tools/hit_falls.py** (`py -3.11 -P -E work/tools/hit_falls.py make STEM [SLOT ...]`) makes
  work/species/<stem>_fall_front / _fall_back .frames.json from the build's battle stance. Nothing is retargeted; the
  template's length is kept.
  - The body turns as one piece about the pelvis and is set down with its lowest trunk or head point on the floor.
  - Legs by two-bone IK: thrown up in the air, then planted on the stance's own foot spots from the landing (knees up
    on the back, stretched on the belly), so the get-up ends on the stance's feet.
  - Arms, head and tail are flung on the impact, then rest. A part under the floor is turned about its own joint just
    enough.
  - Root: a knock-back of 0.6 x the stance height, easing to a stop on the landing tick (8), then still; capped at the
    template's own travel (WARG 100, MAGN 200, DIAX 500).
  - Timing (41 ticks): impact t3-4, landing t8, bounce t10, lying, push up, crouch, the stance from 3 ticks before the
    end. Frame 0 and the end are exactly the stance.
  - Bipeds fall onto the back (0x28) or the belly (0x29). Hovering species (CAND DEMI MAGN DOLP) drop to the ground
    and rise back to the hover.
  - Four-legged species and six-legged INFE roll onto the side for 0x28 (110 degrees, GIZA 135) and flop for 0x29
    (legs fold, belly drops). Their backs are reachable only by a flip over (as Betamon, Penguinmon and Whamon do),
    and the user doesn't want flips.
  - Some stances stand in the ground (GAZI's front feet 21, SERA 11 ...). Lying, they rest on y 0.
- **TRIC / GIZA 0x29 without the glide** (hit_falls.py deglide): the body kept tick for tick; the root a 0.45 x height
  shove only on ticks off the floor (TRIC 652 -> 191, GIZA 150 -> 106).
- **species.json:** slot_frames 0x28 / 0x29 -> the fall files for VEEM GAZI GOMA CAND FLOR TAPI DEMI MUSH KERA FLAM
  KIWI APEM DOLP WARG INFE MAGN SERA DIAB DIAX; 0x28 only for GIZA RAID SABR MGRU; the noglide files for TRIC and GIZA
  0x29. The replaced files stay on disk.
- **Size:** a fall costs 1.3-4.3 KB a slot (the recoils 0.8-1.2). PS1-budget files carry their own "tol" (40 / 6;
  VEEM, RAID 56 / 9; SABR 48 / 8), so the builder needn't coarsen other slots.
- **The pops:** after T's 20:15 rebuild the checker flagged one-tick pops and 150-174 degree turns in VEEM 0x29, GOMA
  0x28, FLOR 0x29, KIWI 0x29, APEM 0x29, MUSH 0x28 / 0x29, WARG 0x28 / 0x29 (plus a 372 knock-back) and DIAB / DIAX
  0x29. S fixed GOMA 0x28 and MAGN 0x28 (its knock-back capped); agent U did the other ten.
  - Causes [V]: the push-up lifted the planted feet with the chest; the pelvis sat on the floor and popped up again,
    closer to the feet than the leg folds, so knees splayed; the IK twist carried from tick to tick gathered about 200
    degrees and unwound in the 5-tick rise; the legs went from thrown to planted in 2 ticks at the belly landing;
    KIWI's backward knees were forced forward.
  - Fixes in hit_falls.py, behind per-slot keys that only U's ten slots set (the POPFIX table): the trunk on the floor
    before the legs are solved, the hip kept beyond the leg's fold reach, no lift from the hands, the stance's twist
    blended in while lying, KIWI's own knee side, a despike pass (smoothing only where a bone turns over 36-38 degrees
    in a tick or a vertex spikes) with a floor repair, and VEEM's encoded depth compensated for his coarse tol.
    Per-slot tol: VEEM 0x29 44 / 6, APEM 0x29 10 / 2.
  - Result [V, the slots as the game plays them]: at most 34.7-38 degrees a tick (was up to 178), no vertex spikes, no
    flips, start and end on the stance (0.0), the root still from tick 8. Checker ok, minor for KIWI 0x29 and WARG
    0x28 (the rigid fall's pelvis offset). make is byte-identical to S's version for every other slot.
  - MMD with the new blobs swapped in memory into the 20:15 builds: VEEM 100,284 (68 B left), KIWI 100,126, APEM
    100,186 (of 100,352).
- **The user, after the GIFs:** "looks great", side falls of the four- and six-legged species included.
- **In game [V]** (T's g11_test of 20:19, with S's first files): in a Mega Cup against Magnadramon, WarGreymon is
  thrown onto his back and gets up, and goes down on his belly and gets up
  (work/out/cleanup_20261119/ingame_cup_magn_falls_exe2019.png). The F1 Anims page plays KIWI's falls (206 from the
  spot). U's files are not in a build yet (T's last round, §30.128).
- **Open:**
  - VEEM 0x28 (made by S's older tool): bone 8 turns 132 degrees in one tick (t30). The POPFIX keys should fix it, but
    VEEM has only 68 B left.
  - VEEM 0x29 floats up to 4.4 units while lying (the depth compensation).
  - Garurumon's 0x29 stagger (he sits back on his haunches) not redone for RAID / SABR / MGRU.
  - If a rebuild changes a 0x21 stance, re-run hit_falls.py make STEM. The builder catches only a skeleton mismatch.
- **Files:** logs work/out/hits_original_20261119/notes_s.md, notes_u.md; popcheck.py there. GIFs (renders):
  gifs/<STEM>_hits_retail_before_after.gif (retail template, before, after; 23 plus 2 noglide, 25 MB) and gifs_popfix/
  (U's 10, 17 MB). replaced_20261119/: the files U replaced and S's version of the tool; wip_pops_20261119/: S's
  unfinished candidates.

### 30.128 The builder's leftovers: no get-up pop, per-tick scale, techs on the floor; the rebuild (2026-11-19) [agent T + me]

- **The get-up pop [V, a debug copy of the builder]:** ground_clamp lifts each frame by the largest need within 2
  frames, averaged. On the get-up's tick 0 (the faint's last pose, on the floor) the need is 0 but the lift was 13-78
  (MAGN 77.8, KIWI 49.4, GOMA 47.7, RAID 42.7 ...), spilled back from the rising ticks, where DW2's lying pose sinks
  40-140 under the floor. The same spill lifted the end 1-7 above the stance, so the stance popped down after.
  - Fix in dw1_new_species.py: ground_clamp(pin=True) for "rise:" slots. The first and last frames keep their own need
    (0), and the lift eases in and out over PIN_TICKS = 6 (4 tried: 6 halves the float on ticks 1-3). FloorPass gets
    pin_start for rise slots too, as a safety.
  - Seen, not changed: the faint 0x2B starts a little lifted too (SABR 8.5, TAPI 6.6). Left so 0x2B stays
    byte-identical.
- **scale_frames:** a frames file may carry a per-tick, per-bone [sx, sy, sz] (slot_frames_blob); a constant "scale"
  works as before. rookie_fixes.py keep_scale makes veem_tech_31 and gazi_tech_33 (Fire Tower) as hops with the slot's
  own scale.
- **techs_by_dw2:** standard_moveset floor_dw2 {"0x91": ["0x2f", "0x30", "0x35"]} gives those tech slots the floor
  pass, with TECH_FLOOR_SMOOTH (0, 1) (the walks' (2, 2) floated his jump kick 30 units for 4 ticks after the
  landing). VEEM 0x2F / 0x30 / 0x35 sank 36-47 units, now at most 18. Listing only 0x35 split a shared blob and pushed
  VEEM to x6.
- **anim_gif.py:** a CLIP "0x2b+0x2c" plays slots one after another in one panel, the root carried on and the eyes per
  slot, so the faint -> get-up seam shows.
- **tools/splice_slots.py STEM:SLOTS:** splices from species.json's slot_frames with a budget check. A splice equals
  what a rebuild gives [V].
- **Rebuild 20:12:45-20:15:21** (rebuild.sh under the lock; backups in work/out/backup_species_20261119_cleanup/):
  build_species_batch for 22 species (eyes, mouth frames and V-pet re-applied by it); DIAB and DIAX spliced, not
  rebuilt; CRAB not rebuilt.
  - Why DIAB / DIAX can't be rebuilt from species.json [V, a scratch rebuild against live]: removing Dynamite Kick
    shifted their tech slots one down, so live has an extra slot (DIAB 0x3B, DIAX 0x3C), and 0x07's cry is on frame 13
    where a rebuild puts it on 16.
  - [V] every rebuilt MMD byte-identical to the scratch build T had checked; TIMs and V-pet records unchanged;
    species_eyes check 21 ok, species_mouth_frames check 5 ok. Against before, only 0x2C / 0x15 of the pop species,
    VEEM's and GAZI's tech slots and S's falls differ (APEM's techs went x4 -> x3: the falls freed room).
  - MMD at 20:15 (PS1 budget 100,352): APEM 100,304, VEEM 100,252, RAID 100,078, SABR 99,956, FLAM 99,834, KIWI
    99,680, TRIC 99,158. Native budgets: INFE 271,028, DIAB 194,942, DIAX 191,804, KERA 148,626, MAGN 140,732, WARG
    138,646, MGRU 110,144.
- **g11_test 20:15:21-20:19:08:** problems 0; G15 faint eyes for 26 types, G17 for 5; native 4 of 156 compiled, 0
  failed, 1 warning; disc 20:17:58, exe 20:19:08 (10,282,253 B).
- **In game [V]** (hidden runs on a copy of the 11-16 save): a Mega Cup against Magnadramon with falls (§30.127), no
  crash; F1 Anims for KIWI (his get-up ends 139 from the spot: Kokatorimon's own root), VEEM (0x31 6 from the spot,
  the hops' net travel) and MAGN; 0 differences after each.
- **Checker after** (work/out/cleanup_20261119/check_after/, check_before_after.txt): T's changes as in the scratch
  run. S's falls added the FLAGs that U then fixed (§30.127).
- **GIFs (renders):** work/out/cleanup_20261119/gifs/: <STEM>_faint_getup_before_after.gif for MAGN KIWI GOMA RAID
  DOLP FLOR MGRU TRIC SABR WARG TAPI; VEEM_0x31 / GAZI_0x33_tech_before_after.gif;
  VEEM_0x2f_0x35_floor_before_after.gif. 14 GIFs, 18 MB.
- **Last round 21:55:39-21:58:54** (splice_batch.sh under the lock "T 21:55:39 ..."; backups in
  backup_species_20261119_cleanup/pre_splice/):
  - Spliced (splice_slots.py): S's goma_fall_front / magn_fall_front 0x28; U's veem_fall_back, mush_fall_front /
    _back, flor_fall_back, kiwi_fall_back, apem_fall_back, warg_fall_front / _back, diab_fall_back, diax_fall_back.
    Sizes: VEEM 100,284 (68 left), KIWI 100,126 (226 left), APEM 100,186 (166 left), MUSH 82,004, FLOR 90,480, GOMA
    83,248; native WARG 139,440, MAGN 140,676, DIAB 195,246, DIAX 192,110.
  - DEMI's split grin (§30.122): mouth_frames_paint.py paint "demi", species.json DEMI "mouth_frames" (default
    closed, profile timing, 17 slots, 93 events).
  - [V] only the 12 named slots differ from the pre-splice backups; every TIM and V-pet record identical except
    DEMI's TIM. species_eyes check 26 ok, species_mouth_frames check 6 ok.
  - g11_test: g3_build problems 0, G17 for 6 types; native 6 of 156 compiled, 0 failed, 1 warning; disc 21:57:52,
    exe 21:58:45.
  - In game [V] on that build: DEMI's mouth frames swap in VRAM (idle closed, happy / eat / hit open and shut on
    time); a Mega Cup run (WarGreymon vs Magnadramon) with falls front and back on both, no crash.
  - Final checker: in the slots this round changed, the only FLAG left is APEM 0x30's old one-tick pop.
- **Log:** work/out/cleanup_20261119/notes_t.md.

### 30.129 WarGreymon stumbles from behind; Infermon's Poison Claw with a claw; g11_play rebuilt (2026-11-19/20) [agents W, X + me]

- **WarGreymon 0x29 (hit from behind):** the user, after the falls: "wargraymon is just too much, no need to faceplant.
  He can just stutter forwards."
  - Agent W: work/tools/warg_stumble.py makes work/species/warg_stumble_back.frames.json, 41 ticks like the slot it
    replaces. From his stance: the chest is thrown forward, two 100-unit catching steps (rear foot t3-t8, left t8-t13),
    knees give, back in the stance from t37. Knock-back 100 (MetalGreymon's), only between the first lift-off and the
    last landing. sound_frames 14 (the landing thud on the second step). Log: work/out/warg_20261119/notes_w.md.
  - Spliced by me (species_slot_splice.py, under the lock): WARG.MMD 138,872 B, only 0x29 differs (4,788 -> 4,220
    B); species_eyes / vpet apply, TIM unchanged, eyes check ok. species.json WARG 0x29 -> warg_stumble_back. Backup:
    work/out/backup_species_20261119_warg_stumble/.
  - g11_test 22:11-22:13 (11-19): problems 0; native 3 of 156 compiled, 0 failed, 1 warning.
  - GIF (render): work/out/warg_20261119/WARG_0x29_hit_back_stumble_before_after.gif. The user (2026-11-20):
    "wargraymon good". Not seen in a real battle yet.
- **Infermon's Poison Claw (0x32, tech 0x25):** the user (2026-11-20): "poison claw on infermon looks a bit odd, it
  doesnt hit with the arm but kind of with the head while the arms go backwards."
  - It was tech_clips 0x25=102, the glTF's ba02@0-20 rear-up on Kuwagamon's root (a 150-unit lunge); legs swept
    back, scale 0.15..7.50 on some bones, bone 21 turned 176 degrees in one tick (checker FLAG).
  - Agent X: work/tools/infe_poison_claw.py (`make` reproduces the file byte for byte, `check` measures) makes
    work/species/infe_poison_claw.frames.json, 19 ticks like before. Front-left leg (chain 11-12-13, pad 14) lifts
    high beside the head t1-t3, chops on t4, lands claw-first in front of his face on t5 (the effect's first hit is
    frame 6 = tick 5), rakes 45 units back t5-t9, sets back on its spot by t14; stance exactly from t17. The other
    five feet planted (foot_ik on world targets minus the root), head level, a 25-unit lunge in the file's own root.
    Encoder "tol" rot 1 / loc 0.5 (the default slid feet 4.2). The mouth pass opens the jaw t3-t17 (a snarl); INFE
    "mouth" "slots" {"0x32": "off"} would keep it shut.
  - [V, X] planted feet slide at most 2.2 (encoder), at most 1.0 under the floor (t16-t17), largest one-tick joint
    turn 58 degrees (was 176); checker 0x32 FLAG -> ok, other INFE rows unchanged. Old slot's fastest tick was t4.
  - Spliced by X under the lock: INFE.MMD 271,028 -> 270,668 B (slot 4,388 -> 4,026; max_mmd 393,216); TIM and V-pet
    byte-identical; eyes check ok. species.json INFE slot_frames "0x32" + "_slot_frames_claw_20261120"; tech_clips
    0x25=102 left (slot_frames overrides it). Backup: work/out/backup_species_20261120_infe_claw/. Log:
    work/out/infe_claw_20261120/notes_x.md; GIF (render) INFE_0x32_poison_claw_before_after.gif. The user: "its
    good". Not seen in game yet.
  - g11_test 19:18:45-19:21:38: problems 0 (log g11_test_build_20261120_infe_claw.log); native 2 of 156 compiled, 0
    failed, 0 warnings; exe 19:22 (log g11_test_native_20261120_infe_claw.log).
- **g11_play rebuilt 2026-11-20** (the user approved Poison Claw and WarGreymon's stumble; everything since the 11-18
  rebuild goes in: Seraphimon §30.118, Diaboromon §30.119, §30.120-30.129):
  - Nothing running; backup of the 11-18 22:05 build: work/out/g11_play_backup_20261120/ (bin, cue, diff, exe, both
    cards; md5-checked). The user's card1.mcd unchanged since 11-18 21:19 (md5 9d4f0a91).
  - g3_build g11_play 19:22:36-19:25:04 (lock "lead 19:22:32 g11_play rebuild"), problems 0; G15 faint eyes for 26
    types, G17 painted mouths for 6; disc 19:24:33. Log work/out/g11_play_build_20261120.log.
  - The patch differs from g11_test's only in the egg chance (rand() % 100 < 20 vs < 100) [V, diff].
  - Native: 20 of 156 compiled (two days of changes), 0 failed, 10 warnings; exe 19:25:37. The 10 are old
    decompiled-code warnings (return-type in battle_main / efe / map / std_main / vs_main, sequence-point in std_main,
    a loop bound in game_menu); g11_test's logs have the same counts per file [V]. Log
    work/out/g11_play_native_20261120.log.
  - Save check on a copy of the cards (savecheck/, savecheck_run.log): the save loads with Infermon (203) as partner;
    F1 Anims, the last tour is now "Diaboromon" (6 slots: 0x08 eat, 0x09 sleep, 0x16 brains, 0x1D, 0x36 Ice Statue,
    then DIAX 0x2E Ice Statue), each 0 from its spot, no crash; Infermon the partner again after, 0 differences [V].
    wshot_01600.png shows Diaboromon's brains training in game. The user's card1.mcd still md5 9d4f0a91 after. Lock
    released 19:26:26.

### 30.130 Hits that hover: MetalGarurumon on a blade tip, Infermon on his legs, Gomamon on his mane (2026-11-20) [agent Y + me]

- **The user (2026-11-20), playing the 19:25 g11_play,** with an arena screenshot of MetalGarurumon rolled over, legs
  up, held off the floor by a back blade: "metalgarurumon flies in the air when hit. fix and look for it in other
  digimon".
- **Cause [V, agent Y, per-tick measurements of the built MGRU.MMD]:** S's 0x28 (hit_falls.py) rolls him 110 degrees;
  from tick 5 to 26 the lowest vertex is bone 14, a back blade (290 long, 18 degrees off straight down at that roll).
  Ticks 8-24 the blade tip is on the floor and the trunk's lowest vertex is 304 above it (0.58 of his height; standing
  it is 166). The screenshot is ticks 8-24 (still 12-23). The roll puts the lowest point outside the legs and loose
  parts on the floor, and MGRU's rig listed only the tail as loose. Not ground_clamp: frames-file slots skip the
  builder's floor pass (it did prop Gomamon's faint, a builder slot).
- **Audit (24 species x 0x28 / 0x29 / 0x2B / 0x2C, plus a scan of every slot):** thresholds from all retail types.
  Propped = 3+ still lying ticks with the lowest point on the floor outside the trunk and the trunk above 0.25 of the
  height (retail lying: median 0, 90th percentile 0.13-0.15; templates at most 0.14). Thrown = airborne above 0.60 /
  0.67 of the height or longer than 15 / 14 ticks (retail's 95th / 90th percentiles); no hit trips it (highest DOLP
  0x28, 0.28).
  - Flagged: MGRU 0x28 (13 still ticks, trunk 0.58, on the blade), INFE 0x28 (15 still ticks, trunk 0.65, 1.04 at tick
    4, on his near limbs), GOMA 0x2B (10 still ticks, 0.29, on his mane tip and tail) and 0x2C (the same pose at its
    start).
  - Seen and left: DOLP 0x2B / 0x2C, MAGN 0x2B, TRIC 0x2B, GIZA 0x2B and GOMA's faint hop go higher than retail faints
    (DW2's own rear-ups and leaps that end in a fall, not a prop). Under the threshold and reading as lying: VEEM 0x28
    (0.23, on his tail), KIWI 0x28 (0.16), GAZI / GOMA 0x28 (0.17), FLAM 0x29 (0.15), APEM 0x29 (0.14).
  - Sheets: work/out/float_20261120/sheets/; tables audit_table_before.md / audit_table_after.md.
- **Fixes (hit_falls.py: FLOAT table, knock_air() moves the root only on ticks with nothing on the floor, `deprop
  STEM` with a DEPROP table; `make MGRU 0x28`, `make INFE 0x28`, `deprop GOMA --species-dir
  work/out/backup_species_20261120_float` reproduce the files byte for byte; untouched slots still reproduce):**
  - MGRU 0x28 -> mgru_fall_front_grounded.frames.json: the blades turned out of the floor about their joint, on his
    chest's side at 102 degrees; trunk 72-96 above the floor on ticks 8-23 (was 304); knock-back 141, only airborne
    (ticks 1-3; was 313 with paws down); 41 ticks; checker ok.
  - INFE 0x28 -> infe_fall_front_grounded.frames.json: the legs give way and the body drops, tipped back (his 0x29
    drop the other way round); trunk on the floor ticks 8 and 10-35; knock-back 68 airborne only (was 227); 45 ticks;
    checker minor -> ok.
  - GOMA 0x2B / 0x2C -> goma_faint_grounded / goma_getup_grounded.frames.json (replace the builder's DW2 faint and
    get-up): body lowered onto the floor, head up to 75 degrees so the mane clears it; trunk 1-3 above the floor lying
    (was 64-77); root and lengths (25 / 25) as built.
  - S's 11-19 MGRU / INFE files no longer reproduce with the current tool (S changed the leg IK after making them);
    the new files carry that change.
  - anim_gif.py: `--tags "BEFORE|AFTER"` for panel labels. species.json: "_slot_frames_float_20261120" notes (bytes
    replace, CRLF).
- **Splice (Y's locks 20:03:05, 20:15:37):** MGRU 110,144 -> 110,900 (limit 524,288), INFE 270,668 -> 271,608
  (393,216), GOMA 83,248 -> 83,272 (100,352). Eyes / mouth frames / V-pet re-applied; species_eyes check 26 ok,
  species_mouth_frames check 6 ok; only MGRU 0x28, INFE 0x28, GOMA 0x2B / 0x2C changed; TMDs and TIMs identical [V].
  Backup work/out/backup_species_20261120_float/.
- **GIFs (renders):** work/out/float_20261120/MGRU_0x28_hit_front_float_before_after.gif,
  INFE_0x28_hit_front_float_before_after.gif, GOMA_0x2b_0x2c_faint_getup_float_before_after.gif ("before: 11-20 19:25
  build" / "after: new, render only"). The user: "good".
- **Not changed:** MGRU's get-up 0x2C (and 0x15, the same animation) rolls belly-up, rests on a blade 2 still ticks,
  then springs up twisting in the air (up to 95): his faint leaves him lying head backward, so a calm get-up needs a
  180-degree turn. MGRU 0x29's root slides 339 with the paws planted. The faint hops above. Told the user.
- **g11_test 20:19:40-20:22:09:** problems 0; native 4 of 156 compiled, 0 failed, 1 warning; exe 20:22:34 (logs
  g11_test_build_20261120_float.log, g11_test_native_20261120_float.log).
- **g11_play rebuilt 2026-11-20 evening:**
  - Nothing running; backup of the 19:24 build: work/out/g11_play_backup_20261120b/ (md5-checked); the user's
    card1.mcd still md5 9d4f0a91 (unchanged since 11-18 21:19).
  - g3_build g11_play 20:22:48-20:25:08 (lock "lead 20:22:44 g11_play rebuild (float fixes)"), problems 0; disc
    20:24:41. Log work/out/g11_play_build_20261120b.log.
  - The patch differs from g11_test's only in the egg chance (< 20 vs < 100) [V, diff].
  - Native: 4 of 156 compiled, 0 failed, 1 warning; exe 20:25:33. Log work/out/g11_play_native_20261120b.log.
  - Save check on a copy of the cards (as §30.129): Infermon (203) the partner, the Diaboromon tour's 6 slots each 0
    from their spot, no crash, Infermon the partner again after, 0 differences [V]. The user's card1.mcd still md5
    9d4f0a91 after. Lock released 20:25:47. The new falls are not seen in an in-game battle yet.
- **Log:** work/out/float_20261120/notes_y.md.

### 30.131 The animation leftovers: Gazimon's paws, Keramon's finisher, Veemon's hit, Tremor, MetalGarurumon's hit back and walks (2026-11-22) [agent Z + me]

- **The user (2026-11-22), on the leftovers list (PLAN "Open from this round"):** "fix please"; after the GIFs:
  "perfect".
- **GAZI stance [V]:** the front claws stood 22.5 / 21.7 under the floor; 0x00 / 0x21 are one animation and 36 of 37
  animations start or end in that pose, so the two front paw pieces of the model are turned 11 degrees toes-up about
  the wrists instead (species.json "mesh_turn", work/tools/species_mesh_turn.py, run by build_species_batch.py after a
  build). No animation re-encoded; stance claws 2.0 / 0.6 under; checker GAZI 7 FLAGs -> 1. GAZI 0x33 (Fire Tower)
  remade by rookie_fixes.py gazi_techs with the legs and tail lifted by IK: deepest 50 -> 12 (encoded at x4; the
  precision is in the file, so splice = rebuild).
- **KERA 0x35 [V]:** rookie_fixes.py kera_finisher re-times the built slot: crouch, a held coil, the spring over ticks
  7-9; fastest joint 294 -> 188 a tick, 2 pops gone; 21 ticks, strike frame 10; FLAG -> ok.
- **VEEM 0x28 [V]:** POPFIX came to 2,478 B (258 over the budget) and kept a 69-degree snap; hit_falls.py `smooth`
  keeps S's fall and eases only the legs over the three snaps: at most 38 degrees a tick (was 132); minor -> ok.
- **WARG 0x33 Tremor [V]:** dw1_warg_anims.py arc(): the right arm on a curved path, the blow faster over ticks 19-23;
  4 pops -> 0; the gauntlet still lands on tick 23.
- **MGRU 0x29 [V]:** the hit lifts him off all four paws (45 up, ticks 1-7) and the 340 knock-back moves only then;
  front paw slide 489 / 337 -> 86 / 85 (the tilt with the body); a stagger, not a fall; checker ok; in game 61 frames,
  ends 339 from its spot.
- **Walks [V]:** MAGN left (lowest point 64-121 above the floor on every walk tick: he hovers by design). MGRU glided
  (paw slide 10.8 / 24.9 / 81 for walk / slow walk / run; Garurumon 3.0 / 4.9 / 15.2): work/tools/walk_plant.py
  re-steps the legs on the template's footstep ticks, paws flat while down: 1.1 / 1.0 / 7.6; same distances in game
  (720 / 1,829 over three loops).
- **Sizes:** GAZI 98,506 -> 99,252 (limit 100,352), VEEM 100,284 -> 100,128 (224 left), KERA 148,626 -> 148,610, WARG
  138,872 -> 138,902, MGRU 110,900 -> 110,994. Only the intended slots (and GAZI's two paw pieces) changed; TIMs and
  V-pet records identical; eyes check 26 ok, mouth frames 6 ok; species.json CRLF, notes quote "fix please".
- **g11_test 18:28-18:31:** problems 0; native 2 of 156, 0 failed, 1 warning; every changed slot played in game
  through F1 Anims (no battle). Screenshots: work/out/leftovers_20261122/ingame_*.png.
- **Seen, not changed:** GAZI's walks sink 51-83; his tail tip goes 34-89 under in his techs (0x2E-0x35).
- GIFs (renders): work/out/leftovers_20261122/gifs/ (10). Backups: work/out/backup_species_20261122_leftovers/. Log:
  work/out/leftovers_20261122/notes_z.md.

### 30.132 Crabmon off the F1 menu; Diaboromon and the boss rebuildable from species.json (2026-11-22) [agent AA]

- **F1 [V in game]:** g3_patch_sources.py's retired-species block writes `DW12_RETIRED_TYPE(type) ((type) == 189)`
  into params.h; devmenu_game.c partner_type() and anim_viewer_game.c Dev_AnimTypeStep() skip it (#ifdef, so a vanilla
  build compiles). Before / after on a copy of the user's card: "Evolve into" and the Anims row go Kiwimon ->
  Floramon. Nothing else offers 189 (no test item, chart box, cup, Mega Cup pool, library script, evolution path). The
  F1 list still holds DigiEgg (205), the boss (206) and the three cup-only Megas on purpose (asked, not changed).
  Battle Mode: a new Crabmon registration can't be made any more [I]; old ones load the stub.
- **DIAB / DIAX [V]:** slot 0x2E + i plays techs[i]; the tech lists were already right. A rebuild differed only in
  0x07's cry (16 vs 13) and the missing unused trailing Dark Shot copy. species.json DIAB "slot_same" {"0x3b":
  "0x3a"}, DIAX {"0x3c": "0x3b"}; the two unhappy-gesture frames files carry "sound_frames": [13]; dw1_new_species.py
  allows a slot_same right after the last tech. Scratch rebuild: DIAB 53/53 and DIAX 52/52 slots byte-identical, the
  same sizes; only the order of the stored animations differs (the game reads them through the slot table). Live dirs
  not overwritten (md5 unchanged); installing a rebuild would raise DIAX's height 860 -> 861 (stale in live).
- Log: work/out/housekeeping_20261122/notes_aa.md; backups work/out/backup_20261122_housekeeping/.

### 30.133 The arena exit's looping ordering table: a retail bug, fixed (2026-11-22) [agent AB]

- **Cause [V, native, a diagnostic exe since deleted]:** a cup runs inside one frame of the field's gameLoop (script
  op 6 -> startTournament -> STD_tournamentMain); STD_battleTickFrame clears, links DR_OFFSETS[X] at org+0x20, swaps
  and draws its own frames; back in gameLoop the frame finishes with the cup's last buffer and its already-drawn,
  never-cleared table, and applyDrawOffset links DR_OFFSETS[X] into the same slot again: the packet's link points at
  itself. Seen at the exit of a lost cup and of a won cup (3-0), not on a win that goes on to round 2.
- **Retail has it** [I, the clean decomp at work/dw1 HEAD: utils2.c:651-652, main.c:3881-3904 / 3972-3975,
  std_main.c:5906-5919]: startBattle re-establishes the frame after a field battle (GsGetActiveBuff, GsSetWorkBase,
  GsClearOt), startTournament doesn't. On a PS1 the GPU DMA would follow the self-link until libgpu's DrawSync timeout
  (about 4 s on the black screen) or hang [I, libgpu asm].
- **Fix:** work/tools/g11_otfix_patch_sources.py (run by g3_build.py right after g11_textfix, always on):
  startBattle's four lines after thunkReinitializeAfterTournament in startTournament. The native GPU's 0x100000 limit
  and message stay.
- **Runs on the fixed build (disc 18:14:01, exe 18:14:58) [V]:** time-up loss, KO loss, decision win into round 2, cup
  won 3-0 with the prize: no line; native 3 of 156 compiled, 0 warnings; PS1 compile 0 warnings; the disc exe's
  startTournament holds the calls.
- Log: work/out/drawotag_20261122/notes_ab.md; backup work/out/backup_20261122_drawotag/.

### 30.134 Gabumon beside Jijimon until the meadow opens; the library dream from 25 prosperity (2026-11-22) [agent AC]

- **The user (2026-11-22):** "move the gabumon to the left side of jijimon instead of drillogemons shop. It will be
  easier for people to talk to gabumon for info regarding evolutions. Then at 25 prosperity he will tell you "I've
  always dreamed about opening a library! But rent is too expensive...", and then he moves down as normal to the
  meadows once it opens up."
- **Placement [V]:** both Jijimon houses (218 ROOM08, and 205 ROOM10 from 220 / 214 / prosperity 50): record 4, a copy
  of Jijimon's record 0 as type 139, talk 9, follow mode 2 range 2000 (watches the Tamer). 218: (-270, 570), rotation
  4000, 300 to Jijimon's left on screen; 205: (-270, 640), rotation 0, in front of the toy shelf (the first spot left
  a 40-unit gap to the back room; a collision-rule walk check now passes with boxes 100 bigger). Placed when 217,
  unless prosperity >= 60 or 717 or 790 (room 209's old rule). Room 209: retail head without his three lines.
- **Lines [V in game]:** "Hi there!|I learn about a new|digivolution every day." (the agent's greeting), then
  GABUDAY's Champion; from 25: "I've always dreamed about|opening a library!" / "But rent is too expensive..." every
  talk. Widest 195 px of 232. Meadow site and library unchanged.
- **Files:** library_dws.py (still the source; caller 1 = the houses; checks the house scripts and rows word for
  word), regenerated GABUDAY.dws / gabumon_room.dws / registry.json; work/maps/jijimon_house.dws, jijimon_house2.dws
  (head lines, section 9); work/maps/file_city_south.json (overrides 218 / 205); native/host/devmenu.c's F1 message.
- **Tests [V, g11_test disc 18:19:41 / exe 18:20:34]:** 24: both houses, no dream; 25: the dream; 59 still there, 60
  at the site (-2250, 1520); 717 at 24: not there; room 209 Drimogemon only; not joined: nowhere; 4 wins (790): not
  there; 8 wins: Jijimon away, no Gabumon; walks past him in both houses, no crash.
- **Inferred:** the lost-life / rescue scene with him standing by (script 212 moves nobody); PS1 heap: his 42 KB model
  now loads in the houses; the test card's Infermon partner (native-only size) already overflows the PS1 heap, so it
  says nothing about a real PS1.
- Screenshots (in game): work/out/gabumon_20261122/ingame_*.png. Log: notes_ac.md; backups
  work/out/backup_20261122_gabumon/.

### 30.135 g11_play rebuilt with the 11-22 batch, without --mega-cup-daily; GIFs pruned (2026-11-22) [me]

- The user, after the leftovers GIFs: "perfect". In: §30.131-30.134; out: the daily Mega Cup test switch (the user
  approved the housekeeping, "fix"; PLAN: drop it when testing is done). g11_play builds from now on: `g3_build.py
  g11_play --evo-item-test --maps work/maps/file_city_south.json --text work/out/text`.
- Nothing running; backup of the 11-20 20:24 build: work/out/g11_play_backup_20261122/ (md5-checked); card1.mcd still
  md5 9d4f0a91.
- g3_build g11_play 18:43:04-18:45:34 (lock "lead 18:43:00 ..."), problems 0; disc 18:45:03; the Mega Cup on days 9 /
  19 / 29 again. Log work/out/g11_play_build_20261122.log.
- The patch differs from g11_test's (18:29) in four files only [V]: dget.c (fillEnabledTournamentTable's `if (1)`
  daily switch), script_common.c (TOURNAMENT_SCHEDULE), file_table_us.c (DGET_REL.BIN's size from that change), dooa.c
  (the egg chance).
- Native: 100 of 156 compiled (AA's params.h macro), 0 failed, 126 warnings, all old decompiled-code ones; per file
  the same counts as g11_test's logs [V]; exe 18:46:20. Log work/out/g11_play_native_20261122.log.
- Save check on a copy of the cards: Infermon (203) the partner, the Diaboromon tour's 6 slots each 0 from their spot,
  no crash, Infermon the partner again, 0 differences [V]; card1.mcd still md5 9d4f0a91 after. Lock released 18:46:45.
  Not seen in game on g11_play: a cup exit, Gabumon in Jijimon's house (both checked on g11_test).
- **GIFs pruned:** 245 render GIFs (1.05 GB), all regenerable with anim_gif.py / make_review.py: gifs/review_20261118,
  gifs/, mouth_20261119/gifs, anim_review(/walks2), previews/warg, infe_walk_20261118/gifs,
  hits_original_20261119/gifs(_popfix), sabr / getup / rookie_fix / cleanup_20261119/gifs,
  backup_species_20261119_crab/review_gifs, mouth_jawless_20261119/gifs, anim_fix/spinning_shot. Kept: the 11 in-game
  GIFs in those folders, the design drafts (tower_activation, city_corruption, final_area, previews/megas), and
  everything from 11-19 22:00 on (warg, infe_claw, float, leftovers). List: work/out/gif_prune_20261122.txt. Left: 163
  GIFs, 555 MB.

### 30.136 The black box on the market's ground: a retail text bug, fixed (2026-11-23) [agent AD]

- **The user (2026-11-23),** with a screenshot of a black box on the market's ground: "I know this is an issue in the
  normal game. plz fiz"; "stay om the ground, just here".
- **Cause [V]:** the shop's "how many" line (updateItemMenuAmountBoxString) uses tab codes; US drawString2
  (script_textbox.c 690-712) clears from the pen to the tab column, and clearTextSubArea (font.c 1299) has no bounds
  check: the clear runs 24 words past the text area (704..767, 256..511) into background tile slot (768, 256), a 48 x 12
  hole of texel 0 (black) in whatever ground tile sits there until the slot reloads. Reproduced on the vanilla native
  exe (retail disc, no mod): the same box [V]. On a real PS1 the fill rounds to 16 words (32 x 12) [I].
- **Fix (G11):** work/tools/g11_textclip_patch_sources.py (new; g3_build.py runs it after g11_otfix): clearTextSubArea
  clips every clear to the text area (cut on the left at 704, shortened at 768 / row 512, empty skipped). Inside the
  area the same words clear as before. Backup work/out/backup_20261123_blackbox/g3_build.py.orig.
- **Checked [V]:** g11_test disc 21:47:09, exe 21:48:29; buying at Betamon's stall leaves the tile slot untouched;
  menus, talks and shops unchanged otherwise. Pictures and log: work/out/blackbox_20261123/ (notes_ad.md,
  ingame_compare_user_before_after.png).

### 30.137 Centarumon -> SaberLeomon; SaberLeomon's care mistakes <= 8 (2026-11-23) [me]

- **The user:** "who can centauromon turn into?" (Andromon / Giromon) -> "it needs something more tbh" -> "SaberLeomon";
  then "Care mistakes 8 or fewer".
- species/g4_proposal.json (CRLF): existing.add_to "Centarumon": ["SaberLeomon"]; SaberLeomon req care "<=3" -> "<=8"
  (requirements belong to the target, so every route into him: Garurumon, Leomon, Raidramon, Apemon, Centarumon). Now HP
  3000, MP 3000, Offense 500, Speed 500, Brains 300; care <= 8; weight 30 +-5; bonus discipline 95 / 50 battles / 40
  techs.
- evo_aim.py [V]: every target still aim 100%; library_dws.py: problems 0, only LIBMEGA.dws changed ("From: Garurumon,
  Centarumon, Leomon, Raidramon or Apemon", "Care: not too many mistakes"). Compiled evolution.c differs only in
  Centarumon's 'to' (0x28, 0x29, 0xc5), SaberLeomon's 'from' (+0x24) and his care 0x0003 -> 0x0008 [V].
- Not seen in game (no evolution run). Log and backups: work/out/backup_20261123_centarumon/.

### 30.138 SaberLeomon's attacks strike on their hits (2026-11-23/24) [agent AE]

- **The user:** "saberleomons attack animation is a bit weird and doesnt match hit".
- **Cause [V, measured in game]:** his tech slots played one of three DW2 cast clips resampled evenly onto Garurumon's
  lengths, so the motion peaked at a fixed share of the slot, not on the hit (Megaton Punch hits on tick 10; its slot
  only swayed the head on ticks 21-23).
- **Now (work/tools/sabr_attack.py `make` reproduces the files byte for byte, `check` measures):** 0x2E Megaton Punch a
  new pounce (rear up, fore paws and open jaw on the target on tick 10); 0x30 War Cry 38 -> 12-13, 0x31 Giga Freeze 33
  -> 13-18, 0x32 Ice Statue 10 -> 13-14, 0x34 Ice Needle 13 -> 8, 0x36 Fire Tower 28 -> 20 (the look kept, a new clock);
  0x39 Howling Crusher plays War Cry's file (hit tick 13). Unchanged: 0x2F Buster Dive (a standing cast that slides
  800), 0x33, 0x35, 0x37, 0x38, 0x3A (Howling Blaster, seen whole in a fight).
- SABR.MMD 99,956 -> 99,948. Backup work/out/backup_species_20261123_sabr/ (keep: `make` reads the 11-19 slots from it).
  g11_test disc 13:14:02, exe 13:15:54. GIFs (renders): work/out/sabr_attack_20261123/gifs/. Notes: notes_ae.md.
- Asked, no answer yet: Howling Crusher with the pounce instead (55 -> 31 ticks: a balance change); Buster Dive as a
  real leap (needs room).

### 30.139 SaberLeomon: the shoulder blades removed; walk, run, front hit and stun loop his own (2026-11-24) [agent AF + me]

- **The user (2026-11-24):** "saberleomon run looks a bit stale from above"; "the hit animation ofsaberleomon doesnt
  look like a hit"; with a field screenshot "he looks absolutely disgusting" -> "the line-y things on his back"; "and
  the walk isnt good"; arena screenshots: "he lands on his side sometimes when hit, just like the issue we had with
  metalgarurumon", "his body floats when poisoned".
- **Blades [V, me]:** DW2's mane gives him two pairs of flat striped blades on the shoulders (TMD object 0, bone 1:
  prims 0 / 5 + 1 / 7 out to x +-254 and 124 above the back; 2 / 4 + 3 / 6 beside the spine), seen from the field camera
  as wings. New work/tools/species_mesh_drop.py (species.json "mesh_drop": object, prims, md5 of the prims' bytes; apply
  / check; records the drop in the build JSON; build_species_batch.py runs it after species_mesh_turn.py, backup
  out/backup_20261124_blades/build_species_batch.py.orig): -288 B, vertex pools and animations byte-identical, the back
  closed underneath. GIF (render): work/out/sabr_blades_20261124/SABR_back_blades_before_after.gif.
- **Measured before [V, AF]:** walks / run: DW2's clips, trunk, mane and tail one pose every tick (0.0 degrees), paws
  78-87 under the floor, sliding 15-44 a tick. 0x28 is the hit he gets (183 of 183 logged hits; 0x29 only from behind):
  rolled onto his side, leaning on a blade tip with the trunk about 205 up (the user's screenshot); without the blades
  it would hover 117-150. Poison only switches his battle movement to 0x23 (the walk); the screenshot's pose matches the
  stun loop 0x22 (also the field's 0x0E-0x12 condition loops): hind paws 138-174 in the air every tick [I: matched by
  pose].
- **Now (AF's tool and frames files: notes_af.md):** run 0x04 (also 0x24) a big-cat gallop: spine bends and twists, mane
  bobs, tail swings, legs reach; paws land on the footstep sounds and slide 0.6-3.6 a tick, nothing under the floor.
  Walk 0x02 (also 0x23, 0x03) a rolling lion walk, paws planted. 0x28: rears with the head snapped back on tick 1,
  crashes flat on his belly, legs splayed, chin up (no side-roll, no faceplant), trunk on the floor, quick get-up and
  mane shake; knock-back 196, stopping on the landing tick. 0x22: a dazed sway, four paws on the floor. Checker 25 / 20
  / 3 -> 26 / 19 / 3.
- SABR.MMD 99,948 -> 99,660 (blades) -> 99,924 (428 B left of 100,352). g11_test disc 16:41-16:44 (problems 0), exe
  16:45 (2 of 156 compiled). In game [V]: 18 front hits each to its end, the field run, walk and stun loop; not seen: a
  real stun or poison. GIFs (renders): work/out/sabr_run_hits_20261124/gifs/.
- **Open:** 0x29 (from behind) still barely moves and 0x03 shares the walk (a stagger needs 1.5-2 KB; asked the user
  whether to lift his PS1 size limit, as WarGreymon's). The rear-up shows about 3 ticks after the slot starts in game
  (not looked into). V-pet sprites not re-run (a full rebuild moves one sprite piece). AE's attack note had landed in
  VEEM's species.json entry: moved to SABR's (backup out/backup_20261124_blades/species_before_note_move.json).

### 30.140 Triangle at a menu: cancel jumps fixed mod-wide (the farm bug) (2026-11-24) [agent AG]

- **The user:** "when you dont have veggiemon all the previous meat farmers conversaaation bugs and shows all different
  conversations at once. For example, you can buy veggies from palmon which should be a veggiemon exclusive".
- **Cause [V]:** at a SELECT, Triangle continues the script right after the menu's text; retail puts a hidden jump there
  (Palmon's to "See you tomorrow.", Vegiemon's to "See ya!"). dw1_script_lift.py copied that jump as raw bytes, so after
  the text rewrite moved everything it kept its retail address: Palmon's cancel landed in Vegiemon's branch (Sirloin,
  then the veggie menu). Mod-wide: 312 such jumps in 56 scripts. The game reads DG.SCN from DW12MAP.BIN, not the ISO's
  copy (why a lift from the ISO matched retail). Retail is fine.
- **Fix 1:** dw1_script_lift.py lifts the cancel jump as a label; all 222 retail scripts round-trip byte for byte, text
  box ids unchanged; the build differs only in cancel jumps.
- **Fix 2 (the mod's own menus had no cancel code: Triangle ran the next instruction; in g11_play the rift's "Enter?"
  jumped you in):** retail's rule measured over 328 menus: cancel means decline (167 the last option, 108 end the
  section, 12 the leave code, 13 a line first, 5 option 1 when that is "no", 23 none). dw1_script_asm.py: SELECT
  defaults to the last option; explicit `cancel @x` / `cancel end` / `cancel next` / `cancel none`; the lifter writes
  the clause into lifted retail menus (round trip kept). The 60 mod menus: none of the defaults buys, warps, fights,
  saves or confirms; explicit targets for the tower floor pages ("Leave"), the library shelf pages (back to the shelf
  menu) and shelf menu (leave), the rift's "Enter?", "Fight!", Greymon's upgrade. List:
  work/out/farm_20261124/mod_menus.txt.
- **In game [V, hidden runs on g11_test]:** Tanemon first talk / daily / the corrupted state; Palmon first talk, daily,
  the buy loop, Triangle -> "See you tomorrow."; Vegiemon first talk, daily, the veggie sale, Triangle -> "See ya!";
  Triangle at Gabumon's "Want to look something up?" (ends the talk), a library shelf page (back to the menu), the rift
  (stays on the rim), a tower floor page ("Come back any time."), "Fight! / Not yet" (no battle). The user's save: slot
  3 has 74, 82, 246; 225, 186, 789, 793 clear: nothing to clear.
- **Open:** 25 retail menus copied into mod scripts keep retail's missing cancel (the market Tsunomon's, the Item
  Shop's): as retail.
- Notes, sheets, logs: work/out/farm_20261124/ (notes_ag.md, menus_before_g11_play.png, menus_after_g11_test.png).

### 30.141 g11_play rebuilt with the 11-23 / 11-24 batch (2026-11-24) [me]

- In: §30.136-30.140. The user had been told everything goes into g11_play when the game closes; no verdict yet on the
  SaberLeomon GIFs (AE's attacks, AF's gaits / hit / stun, the blades).
- Nothing running; backup of the 11-22 18:46 build: work/out/g11_play_backup_20261124/ (bin, cue, diff, exe, both cards;
  md5-checked); the user's card1.mcd md5 2f8cb893 (saved today: a new Agumon game in slot 3 beside the Infermon saves).
- g3_build g11_play (lock "LEAD 17:47:18 ..."): problems 0; disc 17:49:10; log
  work/out/g11_play_backup_20261124/g3_build_g11_play.log.
- The patch differs from g11_test's (17:36) in content in four files only [V]: dget.c (the daily Mega Cup switch),
  script_common.c (TOURNAMENT_SCHEDULE), file_table_us.c (DGET_REL.BIN's size), dooa.c (the egg chance 100 -> 20).
  battle_main.c, doo2.c, file_queue.c and partner_impl.c differ only in the diff's 'index' hash line, their hunks
  identical.
- Native: 7 of 156 compiled, 0 failed, 1 warning; exe 17:50:40; imports KERNEL32 / msvcrt / SDL3 / USER32. Log
  native_build_g11_play.log in the backup folder.
- Save check on a copy of the cards: slot 1 (Infermon, 203), the Diaboromon tour's 6 slots each 0 from their spot, no
  crash, Infermon the partner again, 0 differences (as on 11-22, the same one low-memory line) [V]; card1.mcd still md5
  2f8cb893 after. Lock released 17:51. Not seen in game on g11_play: SaberLeomon, the farm, Triangle at menus, the
  market's black box (all checked on g11_test).

### 30.142 SaberLeomon floated in his happy emote; a new 0x05 for him; the test hook logs drawn positions (2026-11-25) [agent AH]

- **The user (g11_play, fishing at Dragon Eye Lake, screen 6):** "do you see how high saberleomon is in the air".
- **Cause [V]:** his happy emote (slot 0x05, played every few seconds while he idles happy) was DW2's clip retargeted
  and lifted 49 by the build's floor pass: face on the floor, paws up to 80+ over it on ticks 30-46. Not the camera,
  not the idle, not a per-type table.
- **Fix:** work/tools/sabr_happy.py writes work/species/sabr_happy_wag.frames.json (a play bow, bounces, tail wags,
  paw pats; hind paws planted; no root motion); species.json slot_frames "0x05"; spliced; g11_test rebuilt, seen in
  game. Checker: 0x05 FLAG -> ok.
- **Test hook:** `log_drawn` in work/native/game/test_hooks_game.c (doc in work/native/host/testhooks.c): the Tamer's
  and the partner's location, anim / frame, floor point and lowest vertex on screen, bones near the floor. Read only.
- Notes: work/out/sabr_float_20261125/notes_ah.md. Not in g11_play yet.

### 30.143 Seadramon "stuck" while reeling: the original's design, nothing changed (2026-11-25) [agent AI]

- **The user:** "for like 5 minutes I could have it from mid gauge to just below full gauge without reeling him in".
- **[V]** The port's reel value matches the decomp's rod math on the retail Tamer model within rounding; the mod does
  not touch fish.c. He only comes in once tired (powerLeft drains during his runs); mashing faster than 2 ticks per
  press never reels; holding the gauge near full snaps the line. Short rhythmic presses (X 0.1 s on / 0.1 s off, gauge
  between light blue and yellow, let go while he runs) landed him in 75-94 s, 5 of 5.
- Offered, not asked for: a mod tweak so mashing reels. Notes: work/out/seadramon_20261125/notes_ai.md.

### 30.144 The Drill Tunnel sign in English; the "screen_art" registry option (2026-11-25 to 11-27) [agent AJ]

- **The user (screenshot of the retail Ogre sign):** "redesign it to say "drill tunnel" and once ogremon messes with
  the sign it can say "drill me"". Screen 7 (MAP/MAP1/MAYO11): the signs are object sprites 5 (normal) and 6 (Ogre)
  in images/8bpp_1.tim; script 8 section 0x33 shows sprite 6 only during Ogremon's scene (visibility isn't saved).
- **Final design (rev e, the user: "top is good but only for the messed one ... The full sign was nice"):** the
  normal sign is DRILL / TUNNEL in lime on the black board (the 11-25 23:28 art, byte-identical); Ogremon's sign
  paints TUNNEL over in glossy black and repaints a notched N-N-E zigzag that reads ME (flat lime, one drip).
  DRILL ME only during the scene, as retail (the user: "original").
- **New registry option** `"screen_art"` in work/tools/g9_maps.py: replaces a retail screen's picture and map
  images from an edited dw1_map folder, checked by a sha1 base; one row for screen 7 in
  work/maps/file_city_south.json. HD pack: piece 5 21ae6b6599768409, tiles 5bb1f905f90364e4 / 49589c2c6b151af7,
  piece 6 d06bc3cb84577d0c (index backups work/out/hd/pack_index_backup_2026112*.txt).
- Scripts, art and sheets: work/out/drill_sign_20261125/ (notes_aj.md; make_art.py, make_ogre_black.py). Not seen at
  night / dusk; not in g11_play yet.

### 30.145 HD renderer: texture edges stepped row by row at 3x; fixed (2026-11-27) [agent AJ]

- **Seen on** Ogremon's sign in HD (the user sent a crop): slanted edges stepped once per native row; the normal sign
  was smooth only because it is drawn from the background tile.
- **Cause [V where marked]:** in draw_tri (work/native/sdk/gpu_hd.c) a span's start texture position comes from a
  16-bit division plus a truncated step; at 3x an HD pixel corner falls exactly on a third of a texel, the result
  lands a hair under it, the start bias 0x80 did not cover it, and the smooth page index fell one HD pixel short on
  spans starting mid-quad (a sprite's second triangle) [I, from the code]. Off-by-one edge samples below the diagonal
  44 % -> 7 % [V].
- **Fix:** the start bias 0x80 -> 0x1000 (1/4096 texel). 1x frames pixel-identical [V]; HD frames change on edge rows
  only (screen 205 14 %), visibly cleaner [V]. 2x exact in binary [I]; 4x / 5x not run.

### 30.146 MetalGarurumon, Seraphimon and Magnadramon raisable; six species removed; stable evolution item numbers (2026-11-27) [agent AK]

- **The user:** routes "perfect" (Garurumon -> MetalGarurumon, Angemon -> Seraphimon, Airdramon -> Magnadramon); "just
  remove kiwimon from champs, then remove all the suggested rookies"; then "remove dorimon, remove floramon / yes to
  rest", and after the knock-on (Dorimon was the only way into Veemon, Gazimon, Flamedramon, Raidramon, Apemon; Dodomon
  had no target): "Keep Dorimon". Seraphimon's finisher keeps healing (the user: "Keep healing").
- **Megas (207-209) [V, hidden runs]:** partner rows, requirements (approved: all need 6 days, care <= 3, 50 battles or
  discipline 95; MGRU MP 5000 / Def 500 / Spd 600, weight 50; SERA MP 5000 / Def 500 / Brn 600, 40; MAGN MP 5000 /
  Spd 500 / Brn 600, 45; gains summing to WarGreymon's), care / voice / weight from their templates. Each evolved by
  the game's own check and scene, ate, slept, trained, fought a Mega Cup match, saved and loaded. Chart boxes, library
  pages. The checker's three FLAGs were judged false (no animation changed). Magnadramon has 35 bones: native only [I].
- **Removed (type IDs kept as hidden stubs, as Crabmon):** Kiwimon (190), Gizamon (183), Tapirmon (192), Mushroomon
  (196), Candlemon (187), Floramon. Off every route, item, chart box, cup, library page and the test menu; a save
  holding one loads as its template (Gizamon -> Betamon, Candlemon -> Biyomon, Kiwimon -> Kokatorimon, Tapirmon ->
  Elecmon, Mushroomon / Floramon -> Palmon), equipped techs kept [V, crafted saves]. The chart's 9 columns split
  Champions 5 / Ultimates 4.
- **Graph:** 86 -> 83 Digimon, 176 -> 155 links; nothing unreachable, no Fresh / In-Training / Rookie without a target.
  Waits: Tanemon led by Offense outside weight 10-20 (retail); Dorimon led by MP or Brains outside 10-20 (it used to
  become Candlemon; left, listed to the user).
- **Stable item numbers:** each species owns its evolution item number (`evo_item` in species.json); a removed
  species' number becomes the retail item again; new species take never-used numbers (next 0x63). Survivors keep
  g11_play's numbers; MGRU / SERA / MAGN take 0x60-0x62 (retail Frigimon / Mojyamon / Nanimon items). The user's card
  (block 2, a test save at Jijimon's intro) keeps its Dolphmon / Diaboromon / Kuramon / Dorimon items; its 50 Hair
  growers (0x61) become Seraphimon items.
- Notes, graphs, screenshots, backups: work/out/species_routes_20261127/ (notes_ak.md, rounds 1-3). g11_test disc
  22:49:41 / exe 22:50:51. Not in g11_play yet; the fifth egg's hatch in the rebirth box not run.
- **Chart icons (agent AL, art only, not in game):** the user: "chart icons for all the new digimon sucks except
  wargraymon and demidevimon". Cause [V]: fit() outlines with SBOY's index 15 (word 0x0000), which the GPU draws
  see-through; WARG / DEMI are hand-made with a non-zero near-black outline. 19 icons hand-drawn in SBOY palettes 0-3
  (work/out/chart_icons_20261127/: review_sheet.png, chart_mock.png, chart_icons_al.json, notes_al.md). Waiting for
  the user's verdict; wire the grids in as drawn (not through fit()).
