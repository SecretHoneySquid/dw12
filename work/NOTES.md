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

## Appendix: handy numbers (US DW1)

- Agumon: type 3, file `AGUM.MMD` at sector `0xA0B`, `0x1194C` bytes, 36 sectors allocated.
  `ALLTIM` slot at sector `0x3B6 + 27 = 0x3D1`. Skeleton `SKELETON_GABUMON`, 22 bones.
- Partner texture in VRAM: (320, 384), 64 halfwords × 128 lines. CLUT at (16, 488).
- DW2 file tables in `SLUS_011.93`: LBA table at `0x33F94` (`s32 × 0xE5B`), sector table at
  `0x37900` (`u16 × 0xE5B`).
