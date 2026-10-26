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
  - Evolution checks run on the hour, at timer ≥ 24 (In-Training), 72 (Rookie) and 144 (Champion)
    (`partner_impl.c`).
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
