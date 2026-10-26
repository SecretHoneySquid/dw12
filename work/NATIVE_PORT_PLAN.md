# Native PC port of DW1, built ourselves from the decomp: plan and handoff

**Status (2026-10-13, day session):** M1–M4 done. The vanilla and the modded (g3_wipe) game build and run natively,
with sound and movies: title, menus, PS1 saves from raw .mcd cards, every map (242 of 255 screens; the other 13 have
no map file), NPCs, items, battles, evolution, training, arena tournaments, Battle Mode, fishing, curling, death and
rebirth, the final boss and the ending; every one of the 16 overlays has run. Still simplified: the subdividing TMD
handlers (drawn undivided; no use of them seen). Not compared with the PS1 yet: exact battle numbers and timings (M6).
Not yet played by a person. Details in "Progress log" at the end. Everything below marked *(verified)* was measured or
read in this repository; *(inferred)* is reasoning that the milestones must confirm.

## 1. Goal

- **Instant loading.** A screen change reads about 700 KB at PS1 CD speed (`NOTES.md` §20); on PC the reads become file
  reads, so the G7 wipe can become the whole transition.
- **No PS1 limits** where the code allows it: the 100 KB model buffer, the 20 KB tech-effect blocks, the 128 learned-tech
  bits (each is a code or data-format constant, not a hardware wall, once we are off the PS1).
- **Optional extras:** widescreen and HD, from the DW2 port's renderer.
- **The mod stays source-level.** Everything in G1–G7 is a patch script over the decomp; the same patched sources must
  build natively. The PS1 build remains the reference and keeps working.

## 2. Decisions, and why not the alternatives

- **Chosen by the user on 2026-10-13: port DW1 ourselves from the decomp**, reusing the DW2 PC port's ideas and, after
  review, its code (CC0).
- **Rejected: the maintainer's "Digimon World Recompiled" (gitlab ethan4love/psx-recomp-port).**
  - **The release is flagged.**
    - Defender detected `Trojan:Win32/Suschil!rfn` (severity 5) on the 0.3.5 zip. The user reports 21 of 65 vendors on
      VirusTotal for that upload.
    - The package was uploaded twice under one version: Sept 4 20:34 UTC, 29,195,604 B, sha256
      `be2484fc34708c154d28ac729470b12a99e8cdfc431524bd63b746e91e897e38`; and Sept 5 01:34 UTC, 29,195,790 B, sha256
      `b5ac8a122bd57fa34004922db0455a74454f5688925bbedd4fd951774af8b3f1`. The flagged file was the second.
    - The zip was never extracted or run. The maintainer's explanation (a new auto-updater plus no signing certificate)
      is an unverified guess. No update code is in his game repo's v0.3.5 tag *(verified)*.
  - **It is a recompiler of the retail executable.** 1,364 function seeds scanned from retail `SLUS_010.32`, 20 hook and
    patch addresses in `game.toml`, patches guarded by expected bytes at retail addresses *(verified)*. Overlay code
    cannot take hooks and has to be patched on the disc; a patched overlay runs interpreted until it is recompiled
    in the background (`docs/INTERNALS.md`) *(verified)*.
  - **It keeps emulated CD timing.** Its only speed-up, Fast Loading, is broken on this game (his README); the
    framework doc says the runtime "emulates PSX CD-ROM timing faithfully" *(verified)*.
  - **No license file was seen in his port repo.** Single maintainer.
- **Rules for our port** (also in the memory notes):
  1. Never run third-party binaries or setup packages. Read source, build ourselves.
  2. No network code and no auto-updater in our program. After every build, list the exe's imported DLLs and confirm no
     WinHTTP, WinInet or Winsock (`objdump -p`).
  3. Adopt third-party source only after reading it. Record each review in the ledger (section 8).
  4. Toolchain and SDL3 only from their official releases, checksum-verified. Ask the user before installing anything.
  5. No game assets in git; build output goes under ignored paths (`work/out/`, `work/ext/`, `work/native/build/`).

## 3. Measurements (all reproducible)

- **DW1 US C:** 106 files, about 124,000 lines (excluding JP variants and BSS data blobs); only 1 file has inline
  assembly; no `INCLUDE_ASM` *(verified)*.
- **Baseline compile** with Cygwin gcc 11 (x86_64, LP64) against the decomp's own headers:
  `python work/tools/native_syntax_check.py work/dw1 work/out/native/baseline_cygwin -j 8` *(verified)*.
  - **85 of 106 files compile with no errors.**
  - **172 errors in 21 files are all the same thing:** the GTE inline-assembly intrinsics from MWCC's `inline_n.h`
    (`__asm_start`, `__asm_end`, `__evaluate`, `__I_lwc2`, `__I_swc2`, `__I_mfc2`, ...). These become calls into an
    emulated GTE.
  - **2 other errors:** `VS_initializeTrialBattle` and `VS_playDemo` undeclared in the vs overlay (trial-demo code).
  - **64-bit pointer/int casts:** 579 pointer to int and 1,089 int to pointer. **1,506 of the 1,668 are in the three
    near-identical tech-effect script engines**: `src/btl/battle_effect.c`, `src/std/std_effect.c` and
    `src/vs/vs_effect.c`, 502 each (the VM keeps pointers on an `int32_t` data stack). The rest of the game has about
    160: `evl.c` 48, `doo2.c` 26, `script_interp.c` 21, `dooa.c` 13, `model.c` 11, `map.c` 8, `sound_async.c` 8, `efe.c` 5,
    `eab.c` 3.
- **Overlays:** main plus 16 overlays define 5,689 global symbols and none is defined twice (nm over the last build's
  objects), so everything can be linked into one program with no renaming *(verified)*. `loadDynamicLibrary` only reads
  the overlay file to a fixed buffer (`utils2.c`); 22 call sites.
- **SDK usage:** `python work/tools/psyq_coverage.py work/dw1 games/dw2/psyq` *(verified)*. DW1 uses 230 SDK names:
  87 are covered by the DW2 port's SDK layer, 20 come from the C library, and **40 macros and 83 functions are missing**.
  - **Functions missing:**
    - libgs (30): GsClearOt GsDefDispBuff GsDrawOt GsGetActiveBuff GsGetLws GsGetWorkBase GsLinkObject4
      GsMapModelingData GsMulCoord0 GsSetLightMatrix GsSetOrign GsSetView2 GsSetWorkBase GsSortBoxFill GsSortClear
      GsSortFastSprite GsSortObject4 GsSortOt GsSortPoly GsSortSprite GsSwapDispBuff GsTMDdivTNF3 GsTMDdivTNF4
      GsTMDdivTNG3 GsTMDdivTNG4 GsTMDfastNF4 GsTMDfastTNF3 GsTMDfastTNF4 GsTMDfastTNG3 GsTMDfastTNG4.
    - libgte (14): ApplyMatrix ApplyTransposeMatrixLV CompMatrix MulMatrix0 NormalColorCol NormalColorCol3 RotMatrix
      RotMatrixZYX RotNclip3 RotNclip4 RotTransPers3 RotTransPers4 SetLightMatrix TransMatrix.
    - libgpu (15): GetClut GetTPage LoadClut OpenTIM ReadTIM SetDrawLoad SetDrawOffset SetLineF2 SetLineF3 SetLineF4
      SetPolyFT3 SetPolyFT4 SetPolyG4 SetPolyGT4 SetSemiTrans.
    - libsnd (13): SsEnd SsQuit SsSeqClose SsSeqOpen SsSeqPlay SsSeqSetVol SsSeqStop SsStart SsUtAutoVol
      SsUtGetVBaddrInSB SsUtKeyOffV SsUtKeyOnV SsVabOpenHeadSticky.
    - libcd (4): CdRead CdReadSync CdSearchFile StGetBackloc. libetc (2): PadInit PadRead. libmcrd (2):
      MemCardDeleteFile MemCardGetDirentry. libspu (2): SpuGetKeyStatus SpuSetReverbDepth. libpress (1):
      DecDCTvlcBuild.
  - **Macros missing** (the original SDK headers are Sony's; write our own): gte_ldlzc gte_ldv3 gte_rtpt gte_stlzc
    gte_stsxy3, getScratchAddr, and in libgpu: addPrim addVector copyVector getClut getTPage setClut setDrawTPage
    setLineF2 setLineF3 setLineF4 setPolyF4 setPolyFT4 setPolyGT3 setPolyGT4 setRECT setRGB0 setRGB1 setRGB2 setRGB3
    setSemiTrans setShadeTex setTPage setUV0 setUV3 setUV4 setUVWH setWH setXY0 setXY2 setXY3 setXY4 setXYWH setcode
    setlen.
- **Hardware coupling is small:** 32 hard-coded RAM addresses (0x80xxxxxx) in 13 files; no hardware register accesses;
  scratchpad used in 14 files; frame pacing through `VSync(3)` (8 sites, the game logic runs at 20 fps on a 60 Hz sync),
  `VSync(0)` (4) and `VSync(-1)` timers (3); the only BIOS-style call is `ResetCallback` (2) *(verified)*.

## 4. Architecture

- **Reference and reuse: the DW2 PC port** (`games/dw2`, user's clone, read-only, **never run**; LICENSE is CC0).
  About 95,000 lines of C in `src/`, `psyq/`, `backend/` and `host/`:
  - `psyq/` (8.6k lines): the SDK layer, including `gte.c` / `gte_core.h` / `gte_native.h` (GTE emulation),
    `ps1mem.h` (a PS1-RAM arena plus the 24-bit ordering-table link trick), libgpu/libgs/libgte/libcd/libetc/libsnd/
    libspu/libmcrd/libpad/libpress.
  - `backend/` (5.3k): emulated GPU (`psxgpu.c`), HD renderer (`psxgpu_hd.c`, `pgxp.c`), SPU (`psxspu.c`), MDEC
    movies (`mdec.c`), XA audio (`xadec.c`).
  - `host/`: `sdl.c`, `input.c`, `audio.c`, `card.c`, `vblank.c`, `main.c`, `sha256.c`. **Do not take** `update.c` (a
    self-updater: it checks GitHub, downloads a zip, verifies an Ed25519 signature, swaps files, restarts), `miniz/`,
    `monocypher/`, or the dev tools; `imgui/` only if we want a debug overlay.
  - `CMakeLists.txt` is the model: the game's main and all overlays linked into one program; MinGW i686 (`-m32`) or
    x86_64; `-Wl,--image-base=0x01000000 -Wl,--disable-dynamicbase` keeps all game memory below 2 GB so the old
    32-bit pointer idioms keep working; SDL3 from the official MinGW development release.
  - `tools/windows/*` in that repo holds old prebuilt compilers. Do not run them.
- **Our layout (proposal):** `work/native/` with `sdk/` (our SDK headers and implementation), `host/`, `backend/`,
  `game/` (a generated, patched copy of the decomp sources) and `CMakeLists.txt`. Build output stays under
  `work/native/build/` (add to `.gitignore`).
- **Source flow:** export a patched copy of the decomp (G1–G7), compile with MinGW gcc plus our SDK headers. This needs
  a small refactor of `g3_build.py` to export the patched tree before the MWCC build instead of patching in place and
  restoring. **Data flow:** read the modded disc image that `g3_build.py` produces, through `FILE_OFFSET_TABLE`
  (sector to file), so `DW12.BIN`, `DW12NPC.BIN` and the relocated overlays keep working.
- **Memory:** a PS1-RAM arena plus the low image base. Map the 32 fixed addresses with `PS1_RAM()`. Add a debug check
  that every int-to-pointer conversion lands inside the arena or the image. Later, widen the EFE VM's `int32_t` slots
  to `intptr_t` with one script over the three EFE files.
- **Overlays:** link them all; make `loadDynamicLibrary` set the completion flag instead of reading. Open question:
  retail re-reads each overlay's initialized data every time it loads, so a native link must snapshot and restore each
  overlay's data and BSS sections at "load" (*inferred*; check each overlay's init code).
- **GTE:** replace the MWCC intrinsics (`gte_*` macros) with calls into the DW2 GTE core, after review.
- **libgs:** the big new piece: the TMD sorters (GsSortObject4, GsLinkObject4, GsMapModelingData, GsTMD*), 2D sprites,
  frame management. With the DW2 port's perspective-correct HD renderer, the subdividing "div" variants can use the
  plain path. DW2's own game code builds packets by hand (`Gfx_AddQuadsGT4` in `games/dw2/src/main/model.c`), which is
  the template.
- **Audio and movies:** map the 13 libsnd calls onto the DW2 port's `snd_seq.c` / `snd_vm.c` plus the SPU backend;
  MDEC and XA for movies.

## 5. Milestones (each testable)

- **M1 Toolchain and skeleton** *(needs installs; ask first)*: MinGW-w64 (MSYS2 or LLVM-MinGW), CMake, Ninja, SDL3 dev
  release, all from official sources with checksums. Acceptance: a hello-window exe; imports listed. *(Done: Ubuntu's
  mingw-w64 in WSL and Python instead of CMake / Ninja.)*
- **M2 Compile and link:** our SDK macro headers, a GTE shim, and stubs for the 83 functions. Acceptance: all 106 files
  compile, and the link errors are the exact work list. *(Done.)*
- **M3 Platform:** disc-image file layer, memory card, pad, GPU and SPU backends, 60 Hz VSync pacing. Acceptance:
  reaches the title screen. *(Done.)*
- **M4 Bring-up:** new game, overworld (map load, NPC models), battle (EFE engines; the pointer fix), evolution,
  training, shop; verify the overlay-data reset question. *(Done 2026-10-13: every overlay exercised, see the
  progress log.)*
- **M5 Polish:** instant loads (reads become copies), tune the G7 wipe, widescreen and HD, save-file compatibility with
  PS1 memory cards.
- **M6 Regression:** replay the same inputs on PS1 (PCSX-Redux) and native, and compare screenshots and game state.

## 6. Risks and unknowns

- libgs TMD sorting is a long tail of primitive types and lighting modes; the HD renderer must accept our packets.
- Overlay data re-initialization (section 4).
- Timing-coupled logic beyond the 12 `VSync` sites (event ordering, animation counters).
- Pointer-in-int idioms my search missed; stack addresses above 2 GB on x64.
- Sound sequencer behaviour (looping, volume, key-on timing) must match closely.
- Minigames (fishing, curling, Meramon shake) and movies are late tests.
- Our patches use `-requireprotos`-driven workarounds (arrays instead of `.sdata` variables) that are harmless on gcc.

## 7. Next session checklist

(Rewritten at the end of the 2026-10-13 overnight run; the first version planned M1–M2, which are done.)

1. Play: double-click `work/tools/play_dw1.bat` (or build first:
   `wsl -d Ubuntu-24.04 -- python3 /mnt/c/.../work/tools/native_build.py --patch work/patches/g3_wipe.diff`). Have the
   user check sound, movies, controls and feel by hand: everything so far was verified by screenshots, logs and
   recordings, not by playing.
2. Committed on `g4-evolution` (09fa6bd .. 91ad80f and later; not pushed): `work/native/**`, the tools, this plan.
   Build output stays ignored.
3. M5: done: AI-upscaled backgrounds and overlay pieces for all maps (progress log), the G7 wipe on instant loads,
   the area-name banner, HD drawing, smooth backgrounds, the test menu. Next: widescreen.
4. M6: replay the same inputs on PCSX-Redux and native and compare battle numbers and screens.
5. Make `g3_build.py` export the patched source tree directly (today the native build applies the mod's .diff).
6. Todo for the PS1 build: the G7 wipe can leave the area name on screen for good when the next exit comes within
   its 2 s (it resets the timer without removing the name object): fix in `g7_patch_sources.py` at its next rebuild.

## 8. Trust ledger (third-party code we might adopt)

| Component | Source | License | Reviewed? |
|---|---|---|---|
| `psyq/` SDK layer | `games/dw2` (Wyrelade/DW2-PC) | CC0 | no |
| `backend/` GPU, SPU, MDEC, XA | same | CC0 | no |
| `host/` (sdl, input, audio, card, vblank, main) | same | CC0 | no |
| SDL3 dev release | libsdl.org / GitHub release | zlib | no (verify checksum) |
| MinGW-w64 toolchain | official build | various | no |
| `backend/psxgpu_hd.c`, `psxgpu_hd.h`, `psxgpu_hd_int.h` (HD surfaces) | `games/dw2` | CC0 | yes, 2026-10-13: computation, SDL threads and semaphores, malloc, log lines; no I/O, network or processes. Adopted as `sdk/gpu_hd.c` without its GPU path, 16:9 and sharpening |
| `backend/psxgpu_hw.c`, `psxgpu_hw_spv.h`, `shaders/` (GPU renderer) | `games/dw2` | CC0 | not adopted: the SPIR-V shaders come precompiled as byte arrays |
| Real-ESRGAN model weights in `work/vendor/models/real-esrgan/` (ignored): `RealESRGAN_x4plus.pth` (v0.1.0, sha256 4fa0d389...82f1), `RealESRGAN_x4plus_anime_6B.pth` (v0.2.2.4, f872d837...99da), `realesr-general-x4v3.pth` (v0.2.5.0, 8dc7edb9...6292) | github.com/xinntao/Real-ESRGAN releases, downloaded 2026-10-13 with the user's go-ahead (no checksums published; sizes match the release API) | BSD-3-Clause | data only: all three are plain state dicts that `hd_upscale.py`'s whitelisted unpickler reads (nothing else in them); no code from the files runs and no Real-ESRGAN code is used (the architectures are written out in numpy) |
| PyTorch 2.14.1 (CUDA 13.0) with numpy 2.5.4 and Pillow 12.3.0, 31 packages in all (the nvidia-* CUDA libraries, triton, sympy ...) in the WSL venv `~/venvs/dw12-upscale` (outside the repo) | PyPI (files.pythonhosted.org), installed 2026-10-14 with the user's go-ahead as an exception to rule 1 (official binaries, only to run the upscaler; nothing goes into the game). pip checked every file's sha256 against the index; the full list with hashes is pip's report `~/venvs/dw12-upscale-install.json` (torch 23011fe2...0451, nvidia-cudnn-cu13 71f181cd...9e4b, nvidia-cublas 37936a16...5436) | BSD-3 (torch), NVIDIA EULA (CUDA libraries), others permissive | not reviewed as source (binaries). Used only through `work/tools/wsl_upscale.sh` (python -I); the weights still go through `hd_upscale.py`'s whitelisted unpickler, never `torch.load` |

## 9. Tools and files in this repo

`work/tools/native_syntax_check.py` (the baseline compile), `work/tools/psyq_coverage.py` (SDK gap),
`work/tools/g3_build.py` and `g1..g7_patch_sources.py` (the mod pipeline), `work/tools/redux_transition_log.lua`
(load profiling), `work/TRANSITIONS_PLAN.md`, `work/NOTES.md` §14–§20. Outputs live under `work/out/native/`
(ignored).

## 10. Progress log (overnight run, 2026-10-13)

**Toolchain (M1, done).** Ubuntu's signed `gcc-mingw-w64-i686` (13.2, win32 threads) in WSL Ubuntu-24.04, installed
with `wsl -u root apt-get` (user approved). SDL3 3.4.18 official MinGW release, sha256
`cd98158c8d025a816f430a600b4e9526524e6219ee884ec72bd498b80fd3bf58` (matches GitHub's published digest), unpacked in
`work/ext/sdl3/`. Target: 32-bit Windows (i686), so every game pointer fits the game's 32-bit ints.

**Build.** `wsl -d Ubuntu-24.04 -- python3 /mnt/c/.../work/tools/native_build.py [--patch work/patches/NAME.diff]`:
stages the clean decomp from git HEAD (plus the mod diff), generates text headers with the decomp's `gen_text.py`,
applies the native source fixes (fixed PS1 addresses become `PS1_RAM(...)`; a few exact fixes), compiles with
`-fdata-sections`, places every game variable at its PS1 address (`native_layout.py`, from the PS1 build's ELF), links
`work/native/build/<name>/dw1.exe` and checks its imports (KERNEL32, msvcrt, SDL3, and USER32 for the crash message
box; no network DLL). Test runs:
`python work/tools/native_run.py <dir> -- --shot 300,600 --press 150:start:3 --quit-at 900` (hidden window, unpaced).

**Design decisions taken (all reversible):**
- Sony headers from the decomp (`-idirafter`), our wrappers in `work/native/sdk/include` (`#include_next`) override only
  `nextPrim`, `getScratchAddr`, the GTE macros (`inline_n.h`), and add the Psy-Q heap / BSD functions msvcrt lacks.
- PS1 memory layout: main's variables at their PS1 addresses inside `Ps1_Ram` (2 MB linker section), each overlay's in
  its own window, restored on `loadDynamicLibrary` like the PS1's file reload. Needed: DW1 reads whole CD sectors into
  exact-size buffers (MAPHEAD.SCN: 0x6800 bytes into 0x61A8) and relies on what lies behind them.
- Low-memory mirror (host/main.c): NULL plus an offset is RAM on the PS1; access faults below 8 MB are redirected into
  `Ps1_Ram` (base-register move plus single step, or emulated `mov` for folded constant addresses). Division by zero
  gives the R3000 result instead of trapping.
- SDK functions ported from DW1's own retail assembly (libgte, libgs, GsTMDfast* handlers, libgpu details); the DW2
  port's GTE core, GPU rasterizer, libgpu, libetc and libmcrd were reviewed and adapted (CC0, no I/O beyond files).

**Trust ledger update:** `games/dw2` psyq/gte.c, psyq/libgte.c, psyq/libgpu.c, psyq/libetc.c, psyq/libmcrd.c,
backend/psxgpu.c, host/card.c and host/vblank.c reviewed 2026-10-13: no network, process or registry calls; file I/O
only in card.c. The only network code in that repository is host/update.c and two "open link" buttons in
host/settingsui.cpp, neither taken. Later the same night: backend/mdec.c, backend/xadec.c, psyq/libpress.c and the
streaming part of psyq/libcd.c reviewed: computation and log lines only.

**Open items (first written early in the night; sound, movies and the g3 build are done further down):** the
subdividing TMD handlers (drawn undivided), performance and window polish.

**Sound (done, 2026-10-13 night).** DW1's own retail libsnd + libspu (asm/us/main/psyq, 164 functions, 12,670
instructions) are translated to C at build time by `work/tools/mips2c.py` (an R3000-to-C translator: register file,
delay slots, computed jumps as switches over the function's labels, jalr dispatch by retail address; data symbols
from the build's own ELF, so the modded build gets its shifted addresses). Runtime: `sdk/psx_cpu.c` (memory: KSEG0/1
to Ps1_Ram, 0x1F801xxx hardware, else native pointer), `sdk/snd_hw.c` (SPU registers, DMA channel 4, the BIOS
services the library calls; the root-counter-2 sequencer tick runs at 4.2336 MHz / 0x44E8 = 240 Hz from the VBlank),
`sdk/spu.c` (the DW2 port's SPU emulator, reviewed, CD input silent), `host/audio.c` (SDL3 stream, 44.1 kHz).
Verified by recording (`--wav`, `work/tools/wav_levels.py`): menu effects on button presses, map music after a save
loads. Not verified by ear yet. DW1 starts sequenced music only from map scripts and battles (none on the title).

**PS1 RAM at 0x80000000 (identity layout, done).** The exe's image base is now the PS1's RAM address: a 32-bit
large-address-aware exe at 0x80000000 (Windows loads it there; checked with `work/native/tests/high_base.c`). The
linker script is ld's default with `.ps1main` first: `Ps1_Ram` is the image base, main's variables sit at their real
PS1 addresses (ENTITY_TABLE at 0x80133DDC as on the PS1), the rest of the exe follows from 0x80200000, overlay
windows after `.bss`. Why: decompiled code compares pointers as signed ints, and PS1 pointers are negative.
`BTL_spawnEFESubEffect` stops when `(int32_t)context >= (int32_t)model->modelPtr`; for an effect without a model
(`modelPtr` NULL: Agumon's Spit Fire fireball) that is false on the PS1 and was true at the old 0x01000000 base, so
every model-less tech effect silently never spawned and dealt no damage. With the identity layout the whole class
behaves as on the PS1, and PS1 addresses (hard-coded, or in loaded data) are native pointers. The first page of
`Ps1_Ram` is the PE header, so the low-memory mirror gives addresses below 0x1000 a page of its own.

**Battles (working).** Verified with the modded build and the user's save: warp to Native Forest (screen 2), walk to
Palmon (slot 4), its event dialogue, the battle start ("BATTLE" title, HP/MP HUD, "Your Call"), tech effects loaded
(`DW1_BTL_LOG`), Agumon's Spit Fire hitting (Palmon 900 → 808 → 731 → 715), Palmon's techs hitting, the finisher gauge,
Agumon fainting, the lost-battle state and the return to Jijimon's house. Damage values are not yet compared with the
PS1 (PCSX-Redux), so their exactness is unverified.

**Test hooks (host/testhooks.c, game/test_hooks_game.c).** `--log-pos N` (screen, game and Tamer state, partner HP/MP,
every map Digimon with type, script, HP and animation), `--warp N:SCREEN:EXIT` (the game's own walk-off-an-exit path,
once the Tamer walks freely), `--seek N:SLOT:LEN` (walks the Tamer to an entity, camera-aware, and taps Cross), and the
env logs `DW1_BTL_LOG` (the battle's moves and effect slots) and `DW1_EFE_LOG` (every battle effect opcode). Runs are
deterministic: the same inputs give the same frames. `work/tools/map_list.py` lists the 255 screens with their names;
`work/tools/contact_sheet.py` tiles screenshots for review.

**Movies (done).** The four STR movies (OP1, OP2, ED2, EDR) play with sound; `--no-movies` skips them (the test tools
pass it unless a test asks for `--movies`). Pieces:
- STR streaming in `sdk/libcd.c` (after the DW2 port's design): `CdRead2` starts a stream timed on the VBlank clock
  (150 sectors per second at double speed); `StGetNext` assembles each frame's 2016-byte chunks into the ring and
  lets a VBlank pass while the next frame is not due. DW1's movies are 320x176 at 30 fps (5 sectors a frame).
- `DecDCTvlc2` and `DecDCTvlcBuild` are DW1's own retail libpress, translated by `mips2c.py` like the sound library
  (`gen/press_gen.c`): DW1's frames are STR version 3 (DC values predicted per block type), which the DW2 port's
  decoder (versions 1 and 2) rejects. `mips2c.py` now keeps COP0 moves as plain storage and reads data words out of a
  code file (libpress keeps `break_cnt = 0x00FFFFFF` among its code).
- The MDEC (run-length codes to 24-bit pixels) is the DW2 port's `backend/mdec.c`; XA-ADPCM decoding and the
  37.8 → 44.1 kHz resampler its `backend/xadec.c`, feeding the SPU's CD input. Both reviewed 2026-10-13: computation only.
- Finding (verified in the retail code): the game never sets the SPU's CD volume. Retail libcd's `CD_initvol`, which
  `CdInit` → `CdReset(1)` runs (and `startMovie` calls `CdInit` before every movie), sets CD volume 0x3FFF and SPU
  control 0xC001 (CD audio enable). Our native `CdInit` now does the same; without it the movies were silent.

**Pause froze the game (fixed).** The pause screen (`handlePause`, Start) spins on `PadRead` without VSync. On the
PS1 the pad state changes under it because the VBlank interrupt refreshes it; here time passes only inside VSync, so
pausing hung the game for good (in a window too: no events pumped, no unpause). `PadRead` now lets one VBlank pass
when the game polls it 64 times within one VBlank. Found by the crash hunt below: 11 of 16 random-play runs hung there.

**Crash hunting.** `work/tools/native_monkey.py <dir> --card PATH [--seeds 1-24] [--vblanks 60000]` runs parallel
sessions of random play (`--monkey SEED:N`: held directions, Cross / Circle / Triangle taps, rarely Start) with random
warps (`--warp-every N`), from a save. `--watchdog SECONDS` ends a run that has had no VBlank for that long and writes
the game thread's backtrace to `dw1_crash.txt` like a crash; the tool resolves both with addr2line.
`work/tools/native_tour.py <dir> --card PATH` warps to every screen in turn and tiles the screenshots.
`work/tools/native_play.py [--name g3_wipe] [--import-card PATH]` starts a build in a window with its saves in
`%APPDATA%\DW1-Native\saves\<build>`.

**Crash hunt results (modded build, 32 sessions of 60,000 VBlanks, about 9 game-hours of random play with warps).**
- Fixed: a map tile with no image (`updateTileRow` tests one tile's id and uploads another tile's image, which can be
  NULL) made `LoadImage` read address 0. On the PS1 that reads RAM, so `LoadImage` now reads the RAM mirror for
  addresses below 8 MB. The low-memory mirror in host/main.c also no longer requires the base register to be low
  (compiled code folds offsets into it: 0xFFFFF900 there).
- Retail bug, not changed: `getSpeakerName` → `scriptIdToEntityId` returns 0xFF when the speaker is not on the map,
  and `ENTITY_TABLE[0xFF]` reads the text "Mt. Panorama Theme" at 0x801341D8 (verified: the PS1 build has the same bytes
  there) as a pointer, so the PS1 would crash too. Reached only through a random warp into an event screen (238).
- The subdivision log (`[libgs] ... asks for subdivision`, added late) never appeared in the 8 sessions and the
  vanilla screen tour run after it was added: as far as these runs show, DW1 never requests subdivided polygons, so
  drawing the `GsTMDdiv*` cases undivided costs nothing (unverified for battles in every arena).

**Every overlay exercised (2026-10-13, day session).** With new test options and a script disassembler, the rest of
the game was driven to: arena tournaments (STD), Battle Mode (VS), fishing (FISH), curling (KAR), death of old age and
the egg (DOOA, DOO2), a lost life (MURD), the final boss (EAB), the ending (ENDI) and the outer-gym training (TRN2), on
top of BTL, EVL, TRN, SHOP, DGET and MOV from before. All ran without a crash or hang; no new port bug turned up. What
each needed (verified in the scripts and code; useful for players and tests):
- Arena: register with Greymon before 10:00; from 10:00 to 23:00 on that day, step onto the left stairs (step-on
  area 54, script 213 section 0x36), which runs built-in routine 6 (the tournament). A Grade D match ran to the result.
- Battle Mode: two players; the second answers on controller 2 (`tickMenuInput(cursor, 2)`). Each player picks a
  registered Digimon with the face button of its slot (Triangle for the first), then Start. Agumon vs Agumon ran to the
  results screen. Players need a second gamepad (the keyboard is controller 1 only).
- Fishing: the Triangle menu gains FISH on maps 6 and 8 with trigger 45 (the Old Rod) and any food.
- Curling: step-on area 51 of screen 136 once pstat 0x71 is set (talking to the curling Digimon sets it).
- Final boss: step-on area 51 of screen 225 (script 184): Analogman, routine 0x33 (loads EAB), Machinedramon.
- Ending: script 192 section 0x33 (reached by a warp with that section after the boss): routine 0x34 (ENDI), the
  farewell, the Tamer dissolving, then the ending movie and the title.

**Script disassembler.** `python work/tools/dw1_script_disasm.py <disc .cue/.bin> <script id> [--section N]` decodes
DW1's event scripts (SCN\MAPHEAD.SCN = script 0, SCN\DG.SCN = the rest; the map head's SET_SCRIPT tells which script a
screen uses) after the decomp's script.h: conditions, jumps, text, entity moves. It found all of the above; it is also
the tool for reading events while modding.

**More test options (host/testhooks.c).** `--time N:HH:MM`, `--trigger N:ID`, `--pstat N:ID:VALUE`,
`--lifetime N:HOURS`, `--section N:SECTION` (run a section of the current map's script), `--dump-tiles N` (the map's
trigger tiles), `--press2` (controller 2), and the env traces `DW1_SCRIPT_LOG` (every script op and condition, plus a
dump of each script seen) and `DW1_CARD_LOG` (memory card calls). The autopilots walk around obstacles.

**Polish for playing (2026-10-13, afternoon).**
- Settings: `%APPDATA%\DW1-Native\settings.ini` (or `--settings PATH`), written with commented defaults on the first
  windowed run: `fullscreen`, `window_scale` (320x240 times N), `picture` (sharp, integer, smooth) and keys for both
  players (SDL key names, several per button). Player 2's defaults: I J K L, number pad 2/6/4/8 or N M B H for the face
  buttons, Space for Start, so Battle Mode works on one keyboard. Alt+Enter switches fullscreen like F11.
- Audio: the SPU renders up to 0.5% more or fewer frames per VBlank to hold the sound card's queue at about two
  VBlanks (the VBlank clock and the card's clock drift). Measured over 80 s in real time: 30 to 38 ms queued, rate
  within 0.05%, no resets. Before, the queue was cleared whenever it passed 50 ms, a click every few minutes.
- `work/tools/play_dw1.bat`: double-click to play the modded build (`play_dw1.bat vanilla` for the unmodded one).
  `native_play.py` imports the PCSX-Redux card on a build's first run when it has no card yet (never overwrites).
- `native_build.py` moves a running game's locked exe aside (`dw1.exe.old-*`) so a rebuild works while playing.
- Measured: a screen change takes 26 VBlanks (0.43 s) with the G7 wipe and 56 (0.93 s) with the retail fade; the
  map load itself costs no VBlank. Real-time play in the field uses about 23% of one CPU core and 46 MB.
- The exe is a Windows GUI program: no console window. Started without a console (play_dw1.bat), it writes its log to
  `%APPDATA%\DW1-Native\dw1.log`; a crash writes `dw1_crash.txt` next to the exe and shows a message box.
- `DW1_PROFILE=1` prints every 600 VBlanks where the time went. Measured in a window with the user's save and random
  play (100 s): game code about 1% of real time, drawing (the software rasterizer, DrawOTag) 9% (19% on the title
  screen), sound (sequencer and SPU) 2%, presenting (events, texture upload, Direct3D 11) 8%, waiting 80%; the whole
  process 24 to 34% of one core. So nothing needs optimizing for full speed; if CPU use matters later, drawing and
  presenting are where it goes.

**Native source fixes added.** `getEFEDATEntry` was declared `void` while its callers read the `CdlLOC *` that
`CdIntToPos` leaves in the return register (a pointer into its dead stack frame); it now returns that pointer, to a
static. The compiler reports 113 more non-void functions that end without a return (`-Wreturn-type`): each is a place
where the PS1 returns whatever v0 holds.

**Missing returns audited (2026-10-13, afternoon).** Every caller of the 113 was checked against the retail assembly
(`work/dw1/asm/us`) and the native disassembly:
- One differed in normal play and is fixed: `flipTextboxPage` ends without a return after it flips a text box page.
  On the PS1 v0 is then still the caller's: a box pointer in `tickItemMenu`, `tickCardMenu` and
  `renderItemMenuItemList`, or the menu tick's own address in the others (`tickUIBox` calls through v0), so those
  menus count the flip frame as busy, while `tickItemKeeperWindow` (which tests for exactly 1) does not. Natively it
  returned 0. It now returns 2, which gives every caller the PS1's decision. Checked: the shop's Buy list (screen
  131, section 0x52) and the new-game naming box give the same frames as before, with held directions too; 16
  random-play sessions of 40,000 VBlanks ran clean.
- No difference: the 72 EFE variable operators (results never used); `_sin`, `getItemOptionColor`, the three
  `calculateElementBonus` (every TYPE_FACTORS value is one of its cases), `playSound(8, 0)` and the sound-load
  callback have no reachable path off the end; the three `startEFE` return `runEFEScript`'s value on the PS1 (tail
  calls) and natively too (checked in the disassembly, so it rests on the compiler's code).
- Left alone, garbage on both machines and only reachable through bad data: `getEntityFromScriptId` for a script id
  that is not on the map (native gives 8, the PS1 the caller's v0), `VS_getFirstSpecialMove` for a Digimon without a
  finisher (native -1; all of vanilla's playable Digimon have one; worth keeping in mind for new mod Digimon), and the
  error paths of the three `setupLoadedEFEFile` load callbacks.

**Screen-change wipe on instant loads (2026-10-13, evening).** The user's first play test: sound and controls good,
but the wipe showed black behind its line. On the PS1 the G7 wipe covers the old screen with black, loads under the
cover (4–5 s) and then uncovers the new screen; natively the load takes no time, so the black only looked wrong. Now
one sweep goes straight from the old screen to the new one: behind the line the new screen (live), ahead of it the
old screen's last frame. The screen is never black. The line crosses in 10 frames (0.5 s).
- `sdk/wipe.c`: `Native_WipeSnapshot` copies the frame drawn last (the current drawing area: the game shows each frame
  one loop after drawing it, so that frame is complete and is the next one shown). `Native_WipeShow` asks for columns
  of it over the frame being built; `GsDrawOt` writes them right after the frame's ordering table
  (`Native_WipeApply`), so the window and test screenshots show the same picture. It also draws the line.
- Game side: `MOD_FIXES` in `native_build.py`, edits applied only to builds with that mod code (markers
  `dw12TickChangeMap`, `DW12_PROF`; vanilla has no wipe). Mode 3 of the G7 wipe object: `dw12StartSweep` takes the
  snapshot, works out the direction as before, calls `changeMap` at once and starts the sweep.
- Every map change sweeps, not only walking exits (tiles 110–119): the user's second test found Green Gym → File City
  and the way into the forest still fading. Those are scripted changes (`WARP_TO` from a step-on area: area 51 of
  Green Gym runs script 108 section 0x33), as are doors and story moves; `scriptTickChangeMap` now sweeps too. While
  a fade runs it keeps the original fade: fleeing a battle fades to black and warps back through it.
- The area name is no longer drawn in the middle of the screen: on the PS1 it sat on the black loading screen; over
  the swept-in screen it sat on the Tamer for 2 s. It now comes in a drop-down box (the next entry).
- The new screen comes in from the side the player walked toward on screen: left, right, top or bottom (the user's
  request; G7 only had left and right). Walking left, the line enters at the left edge and moves right; walking
  down, it enters at the bottom and moves up (the user's choice between that and "the line moves the way you
  walk"). A vertical sweep crosses the 240 rows in the same 0.5 s.
- How the direction is found (`dw12SweepDirection`): the D-pad the player last walked with (DW1's D-pad is
  screen-relative), recorded every walking frame (`dw12NoteDpad`) and used when it is under 3 s old. A diagonal
  picks the screen edge of the two that the Tamer is nearer, in proportion to the screen (his picture position is
  the GTE projection plus `DRAWING_OFFSET_X/Y`: DW1 offsets drawing on the GPU). Without recent walking (story warps)
  his heading decides, projected on screen.
- The first version used only the heading, and the user found three wrong directions around File City (back up
  from screen 180 swept from the left; the way to the forest from the left or from the bottom). Exits that run a
  script (step-on areas) walk the Tamer on to a warp point first, so his facing at the change is the script's
  walk: File City's way to the forest ends walking down-left (heading on screen -7, +15: "down"). With the D-pad:
  that exit sweeps from the left, 180 back up to File City from the top, File City down to 180 from the bottom.
  Exit tours on all 241 screens (step-on areas and walking exits, 2,204 changes): all swept, no crash; five diagonal
  decisions checked against screenshots; 16 random-play sessions, clean.
- The line is a thin soft dark seam (the user's choice, less noticeable than the G7 silver line): `sdk/wipe.c`
  scales the brightness of 4 columns across the boundary to 75%, 50%, 50%, 75% (`LINE`). A first version drew it
  black with the GPU's subtractive blend: that subtracts a fixed amount, so dark grass next to it turned pitch black
  and the line read as a 12-pixel black band; scaling fades dark and bright ground alike.
- No walking for 0.5 s after any change (the user's request: a direction still held from the last screen walked the
  Tamer straight on, into a wall or back out of the exit). `dw12WalkPaused` (30 VBlanks from the change, by the VSync
  counter, so it always runs out) hides the D-pad from `tamerTickWalkingState` only; talking, menus and scripts still
  see it. Measured walking off screen 2 into screen 0 with the direction held: before, the Tamer walked again 6
  VBlanks after arriving and was back on the exit tile after 12; now he stands for exactly 30 VBlanks, then walks.
  16 random-play sessions of 40,000 VBlanks with it (137 sweeps): clean.
- The frame drawn in the loop of the change shows the new map with the old camera's origin and view (`gameLoop` sets
  them before `tickObjects`); on Green Gym its background sat 48 px off with black above. The sweep starts at step
  -1, so that frame stays under the old screen and the line. From the next frame the new map is settled.
- Edge cases: an exit reached during a sweep waits until the sweep ends (else the frozen frame would contain the
  first line); a running sweep is checked by its object, so a removed object never blocks an exit. The sweep ends
  when the game leaves the field (`GAME_STATE`).
- Map head scripts often give control back at once (`setMovementEnabled` → Tamer state 0), so the player can move
  during the sweep, as during the PS1 reveal.
- Verified: every screen id by warp (242 ok; ids 50, 61, 239–246 and 250–252 are not screens and crash the same on
  the build before); on each screen the first new-screen strip shown matches the settled picture except where the
  Tamer, the partner or drifting fog (Misty Trees, Sewer) move; real exits walked back and forth between screens 0
  and 2 (`--seek-tile`), one line per frame; 32 random-play sessions of 40,000 VBlanks with warps, clean.
- Verified after the scripted changes joined: on each of the 241 screens, warped in and walked onto the nearest
  step-on area 51, areas 52–59 and the walking exits: 2,926 map changes (Green Gym ↔ File City, the forest screens,
  doors, ...), every one a sweep, no crash or stall; 16 more random-play sessions (142 sweeps), clean. Both play builds
  rebuilt: the modded one sweeps, vanilla keeps the retail fades. `DW1_WIPE_LOG=1` logs each sweep's start and its
  direction decision (screen, facing, heading on screen, D-pad, side).

**Area-name banner (2026-10-13, evening).** The user's request: the area name in a small box that drops down when
the Tamer enters a new area. When the area name changes (and a scripted change asks for the name, as the PS1 did),
a box like the game's dialogue boxes (its border, colour 1, see-through) drops in from the top once the sweep is
done (0.3 s, eased), stays 2 s and slides back up. Centred; a long name starts right of the clock (top left).
- Game side (`MOD_FIXES`): object 0xFD1, `dw12StartBanner` / `dw12TickBanner` / `dw12RenderBanner`, started from
  `dw12StartSweep`; it ends early when the game leaves the field.
- `sdk/banner.c`: the game draws the name with its own `drawString` into its text area (VRAM 704, 256, 4-bit). That
  area is shared with dialogue boxes and menus, so the row is saved first, the name copied out as pixels through the
  font palette (unshaded, as `renderMapName` drew it), and the row put back. The copy is written over the box after
  each frame's ordering table, like the sweep. The US names are padded with spaces for centring
  ("        Green Gym       "): the blank columns are trimmed.
- Verified: frames of the drop-in and slide-out; the longest name ("Mt. Panorama Spore Area", 182 px) clear of the
  clock; exit tours on all 241 screens (2,204 changes, 1,482 banners of 42 to 182 px, none empty), no crash; 16
  random-play sessions (82 banners), clean. `DW1_WIPE_LOG=1` logs each banner and its width.

**HD drawing (2026-10-13, evening).** The user found the picture low-res and pixelated. The game now draws at 1x to
8x the PS1's 320x240 (`hd_scale` in settings.ini; `auto`, the default, follows the window up to 4x; F2 switches
1x-4x while playing). Sharp: the Digimon, the Tamer, NPCs, technique effects, text, menus and the HUD. Not sharper:
the pre-drawn backgrounds, which are 320x240 pictures (the next step when the user wants it; see §7).
- `sdk/gpu_hd.c` / `gpu_hd.h`: the DW2 port's HD surfaces (`backend/psxgpu_hd.c`, CC0, reviewed, see §8), software
  renderer only. Each draw / display buffer is drawn a second time at S x S pixels per VRAM pixel, with the PS1's
  rules per pixel; textures and palettes are read from the 1x VRAM, which stays exactly as the PS1 would leave it
  (the game reads it back; with scale 1 nothing of the HD path runs). Primitives are queued and drawn at each sync
  on up to 8 threads (rows split between them, every thread walks the queue in order, so the result does not depend
  on the thread count). Sprite-like textured quads keep their texels on the 1x pixel grid, so pixel art stays exact.
- `sdk/gpu.c` passes every primitive, fill, upload and VRAM copy on after its 1x work (the DW2 port's hook points);
  `libgpu.c` `PutDrawEnv` and `Gpu_SetDisplay` register the buffers. `Gpu_ReadDisplay` returns the HD picture.
- The sweep (`wipe.c`) keeps an HD copy of the old screen too; the banner (`banner.c`) writes its text into the
  HD surface as S x S blocks, as the game's own text is drawn.
- `host/video.c`: the window scales an HD picture smoothly (a 1x picture by the `picture` setting) and converts and
  uploads it only when it changed (`GpuHd_Serial`: the game draws 20 frames a second, the window shows 60).
- Test option `--hd N`; `native_monkey.py --hd N`.
- Measured (i5-13400F, random play): 3x in a window about 1.0 to 1.2 cores, 4x about 1.2 to 1.5 cores of 16 (1x:
  0.2); 4x fullscreen at 1080 rows 1.2 to 2.8, with time to spare each frame. Drawing the surfaces runs on the
  threads (the game thread waits about 7 to 20% of real time for them). `auto` picked 1x to 4x for window scales 1
  to 4 and 4x for the 1080-row fullscreen, and followed a window resize.
- Not sharper either: effects that copy the frame into a texture (they read the 1x VRAM) and the movies (24-bit,
  shown at 1x).
- Verified: the same screen at 1x and 4x (Green Gym; the 4x picture sampled at the 1x pixel positions differs in 3% of
  the pixels, the edges of 3D models); a battle at 3x (effects, HUD, damage numbers, dialogue); the sweep and the
  banner at 3x; 16 random-play sessions of 30,000 VBlanks at 3x with warps, clean; both play builds in a window.

**Smooth backgrounds (2026-10-13, night).** The user's next step after HD drawing: the backgrounds, first with a
filter (AI upscaling later). DW1's backgrounds are 128x128 tiles of 8-bit pixels with one palette per map (day,
evening and night versions, and 25-frame transitions between them), plus overlays: pieces of the same art drawn in
front of characters. Drawn at the HD scale, they now come from a smooth copy instead of their blocky pixels.
- The game marks them (`EXACT_FIXES`, so vanilla too): `Native_MapPrim(prim, 1)` after each map tile in
  `renderMap`, `(prim, 2)` after each map overlay in `renderMapOverlays` (not snowflakes, not the mist). `DrawOTag`
  passes the mark to the GPU per packet (`Gpu_SetSmooth`); `GsDrawOt` clears the marks after the frame.
- `sdk/gpu_hd.c` "smooth pages": a marked primitive is drawn from a copy of its 4- or 8-bit texture page through its
  palette, resampled to 256*S square with Catmull-Rom. A copy is rebuilt (on the drawing threads) when a VRAM write
  touches its page, its palette or, for the tiles, the tile area: a tile scrolling in, an evening palette, each step
  of a transition. The tile slots (VRAM 768..1023 x 0..383, slot = tile x mod 4, y mod 3) hold neighbouring tiles, so
  the tile pages read across slot borders with wrap-around and the tiles join without seams.
- Overlays: their empty parts are black with the semi-transparent bit, drawn additive (no change): such texels are
  never blended into a neighbour, and stay exactly as they were. Where an overlay pixel is the same art as the tile
  under it (the 1x texels match; the tiles record theirs per surface pixel), it takes the tile's smooth colour, so the
  cut-outs do not show their outline. The first version showed a light and dark fringe around Jijimon's box.
- Drawn with the interpolated texture coordinates of the HD pixel, without the PS1's dither (it would bring back a 1x
  grid). Their texture coordinates wrap by modulo: the copies are 256*S wide, a power of two only for S = 2, 4, 8 (the
  first version masked, and 3x showed scrambled tiles).
- Settings: `backgrounds = smooth` (default) or `sharp`; F3 switches while playing; test option `--backgrounds`.
  `DW1_HD_DEBUG=1` paints overlay pixels that are not the tile's art magenta.
- Verified: Green Gym at 4x, File City, Jijimon's house, Native Forest at 3x and 2x; a 7,800-VBlank walk with warps
  at 1x and 3x (the 3x frames shrunk to 1x match the 1x frames: no wrong or stale tile); the 16:00 evening transition
  (the 3x frames track the 1x colours within 0.1 on average); CPU at 3x the same as sharp backgrounds (about one core);
  16 random-play sessions of 30,000 VBlanks at 3x with warps, clean; both play builds in a window.

**Upscaled backgrounds (2026-10-13, late night; in progress).** The user's plan after the filter: AI-upscaled
backgrounds, a few sample screens first. The pipeline was built and tested with stand-in pictures, then run with
three Real-ESRGAN models (weights downloaded with the user's go-ahead, see §8) on four sample screens.
- Counts (`dw1_disc.py` on the US disc): 242 .TFS files, 6,047 tiles, 5,059 different ones; 130 maps have 3 palettes
  (day, evening, night), 109 have 1, three have 4 or 5.
- `work/tools/hd_tiles.py extract`: rebuilds a map's whole background from its .MAP grid (`loadMapSetup`: width,
  height, tile ids, -1 = none) and .TFS tiles (`setupMap`: one header word + 128 x 128 bytes per tile, row by row),
  through palette 0. Upscaling the whole background, not tile by tile, gives no seams. `pack` cuts the upscaled
  picture back into tiles: `<pack>/<map>/<FNV-1a 64 of the tile's bytes>.png`, `<map>/palettes.bin`, `index.txt`.
- `work/tools/hd_upscale.py`: Real-ESRGAN's two architectures (RRDBNet, SRVGGNetCompact) written out in numpy, on the
  CPU, no PyTorch; the .pth file is unpickled with a whitelist (an OrderedDict and torch's tensor rebuild, nothing
  else), so the file can only hold numbers. Checked with random weights against a direct convolution and torch's
  pixel-shuffle order. Measured: the large model about 19 s per 128 x 128 tile (about 10 min a screen), the small one
  about 1 s. Run as `python -P -E` (nothing imported from the current or the script's folder; `-I` would also hide
  the user site, where numpy is). numpy's OpenBLAS here uses at most 2 threads (its build says MAX_THREADS=2; the
  first run used 1.7 cores), so patches go to worker processes (`--jobs`, default 6; the same result to the bit).
- The models take the backgrounds' grain (grass, sand) for noise and paint it flat; `hd_upscale.py grain` puts the
  source's fine texture back (the high frequencies of a Lanczos resize, faded out at the model's own edges).
- `sdk/gpu_hd.c` "an HD pack": tile pages look up each slot's picture by the hash of its 128 x 128 texels in VRAM
  (nothing in the game changes), load the 12 slots' pictures side by side (`SDL_LoadPNG`, measured 18 to 20 ms, under
  a game frame) and keep 32 in a cache. Under palette 0 a picture is drawn as it is; under any other palette each
  pixel moves with the texels around it (their current colour plus the pixel's own difference from their palette-0
  colour, scaled by how their brightness changed, weighted by distance and likeness), so one picture serves day,
  evening, night and the 25 steps between. 5-bit colours with an ordered dither at the drawing resolution. Tiles not
  in the pack keep the smooth copy. Pack folder: `--hd-pack DIR`, else `hd` next to dw1.exe.
- Overlays: an overlay crossing a page edge is drawn with its texture a texel short (`buildMapOverlayPrim`,
  verified in the code), and their 1x colours differ from the tiles under them (counted: in Native Forest 97% of
  overlay pixels within 8 of 31 in every channel, in Jijimon's house only 62%). That they are the same picture with
  other palettes is inferred from block means matching. So an overlay is now tested when queued: its texels against
  the tiles queued under it this frame, in 8 x 8 blocks of means; when 60% of the blocks agree it is a cut-out and
  takes the tile's colours (smooth or upscaled) wherever a tile is under it. Overlays that show other art (File
  City's torch flame: 0 of 10 blocks) keep theirs and still animate. Smooth backgrounds use the same rule.
- Settings: `backgrounds = upscaled` (default; smooth where the pack has nothing), `smooth`, `sharp`; F3 cycles.
- Verified with stand-in packs (a Lanczos 4x resize, and the same inverted so every pixel from the pack shows):
  Native Forest, Green Gym, File City (day and night), Jijimon's house at 2x to 4x; nearly the whole screen comes
  from the pack, cut-outs included; no seams at tile edges; the night picture follows the night palette; CPU in
  random play the same as smooth backgrounds.
- Left: small overlays that are partly other art (a 24 x 16 one in Native Forest) still show their own copy; the full
  answer is upscaling the overlay images too (from the .MAP files).
- Samples (File City, Native Forest, Green Gym, Jijimon's house; in-game comparisons at 4x in
  `work/out/hd/cmp_ai/`, ignored): `realesr-general-x4v3` (small) draws sharp edges but paints grass flat; with the
  texture step it is the crispest on foliage; about 40 s a screen on 6 processes. `RealESRGAN_x4plus_anime_6B` paints
  grass into flat patches with crack-like artefacts: not usable here. `RealESRGAN_x4plus` (large) is best on grass,
  objects and lettering, a little soft on foliage (the texture step helps); about 200 s a screen on 8 processes, so
  all 242 maps (6,047 tiles) would take about 12 hours on the CPU. Pack size: about 0.42 MB a tile, about 2.5 GB for
  everything.
- Waiting for the user: which model, and whether to run all maps on the CPU overnight or install PyTorch for the GPU.

**Port fixes from the user's play (2026-10-13, late night).** Two reports: scolding lowered discipline, and some
Digimon had odd eyes (a Tsukaimon with extra eye rings beside its eyes). Both were PC-only behaviour of code that works
on the PS1 by accident; `work/tools/native_call_audit.py` now looks for the whole class.
- Scold: the US `partnerTickPraiseScold` calls `handlePraiseScold()` without its state (4 scold, 15 praise). Verified
  in the PS1 code: `a0` still holds the caller's own argument there. On the PC the callee read a stray stack word, so
  a scold was handled as a praise (discipline -5). Fixed (EXACT_FIXES) by passing it. The same function leaves
  `happinessDelta` unset for a deserved scold (`ITEM_SCOLD_FLAG` 1: the partner refused an item or its favourite
  food while hungry, or pooped outside a toilet; discipline +8); the PS1 adds register `s1`, which there is still
  `tickObjects`' loop index (the partner's slot in `WORLD_OBJECTS`): `game/ps1_registers.c`. Verified in game with
  the new `--partner` test option: scold +2 discipline / -10 happiness, praise -5 / +(discipline/10 + 2). The
  deserved-scold path is verified in the code only (no test drives a refusal yet).
- Eyes: `tickAnimation`'s texture copy (op 0x3: eye and mouth frames, used by 155 of the 180 Digimon) reads x and y
  from one word, x before the `++` that y does, as two arguments of one `MoveImage` call. C leaves the order open; the
  PS1 compiler goes left to right, gcc did y first (verified in both disassemblies: x from byte 9 instead of 7), so
  every frame landed at the left edge of the Digimon's texture page. Fixed with explicit temporaries. Verified with
  the new `--dump-vram`: a control build without the fix shows the misplaced eye frames on Tsukaimon's, Agumon's and
  the Tamer's pages; the fixed build matches the intended layout.
- `native_call_audit.py`: preprocesses every game file as the build does and checks all 14,750 direct calls against
  their definitions. Calls with too few arguments (the PS1 reads whatever the register holds): besides the scold,
  `renderString`'s shadow in `renderCardCount` (PS1: the saved return address, a shadow) and 7 calls in
  `renderEvoChartDetail` (PS1: 0, from the line drawing above), `setActiveAnim(0xc)` in two script ops (PS1: `a1` as
  `scriptNPCStartAnimation` leaves it, `Native_NPCStartAnimationA1`), Battle Mode's `VS___tickVSInput()` (PS1: the
  input object's instance id). All fixed; the audit now finds none. `--order`: calls whose arguments depend on the
  evaluation order: only the eye copy (the other 13 call read-only helpers). gcc's own `-Wsequence-point` had
  flagged the eye line among 128 other warnings; the rest it flags are `ld = ld = load` style (harmless).
- `--uninit` (gcc `-Wmaybe-uninitialized`): 50 locals possibly read unset (many duplicated across the three effect
  overlays). Triaged so far: most are switches that cover every value the game produces, or loops that always set
  them (`highestStat`, `slot`, `index`); the text advance `adv` carries over from the previous glyph on both
  machines (only a line starting with a full-width space would differ). Left to go through: `rotationY`
  (`map.c:3526`), `entityId` (`tamer.c:1056`), `m` (`renderFeedingItem`), the effect overlays' `entity/scale/value/
  cy/f0/f1`, `trn2_hud.c:241` (`t`, `result`: definitely unset), and the script switches. gcc misses some (it did not
  flag `happinessDelta`), so this list is a start, not complete.
- Mod (PS1 too): four imported Digimon kept their template's texture copies in a few animations (Apemon 0x2A,
  Gomamon 0x1D/0x1E, Triceramon 0x1D/0x1E, WarGreymon 0x1D), which paste the template's eye-frame rectangles over
  their own texture. `dw1_new_species.static_variant` no longer keeps them, and `g3_build.py` strips any left
  (`dw1_mmd.strip_texmove_mmd`, re-encoding only the animations that had them; checked: everything else is byte for
  byte the same).
- New test options: `--partner N:STATE` (what the Triangle menu starts: 4 scold, 15 praise), `--evolve N:TYPE`,
  `--dump-vram N`; `--log-pos` shows the partner's state, discipline and happiness.
- The mod disc was rebuilt for the strip: `python work/tools/g3_build.py g3_wipe --evo-item-test` (the play disc has
  always been built with `--evo-item-test`, which points the evolution items at the new species; a plain rebuild
  drops that). Against the previous disc's patch the only change is the four MMD sizes; disc check: 0 problems, all
  215 MMDs and 196 texture slots read back. The previous disc and patch are kept in `work/out/backup_g3_wipe_20261013/`.
- Battle Mode's input objects are instances 0 and 1 (`vs_scene.c`: one per player), and the JP version's
  `VS__tickVSInput` passes its instance id explicitly (`vs_hud.c`), which is what the US fix now does.
- Verified after rebuilding both play builds: scold +2 / -10 and praise -5 / +7 in both; 8 random-play sessions at 3x.

**AI-upscaled backgrounds, all screens (2026-10-14, night).** The user approved the GPU route.
- PyTorch 2.14.1 with CUDA 13.0 in a WSL venv (`~/venvs/dw12-upscale`, 5.4 GB; trust ledger §8). The RTX 4060 Ti
  measures 9.3 TFLOPS fp32 there (the CPU path: about 0.2). `hd_upscale.py --device cuda` runs the same two networks
  written with torch's tensor operations; the weights still come from the whitelisted unpickler. GPU and CPU agree
  within 1 of 255 on a whole screen. `work/tools/wsl_upscale.sh` runs it in the venv with `python -I`.
- `hd_tiles.py extract --all`: 241 map files (screens whose folder has no file are skipped; maps are named
  `MAP<folder>_<name>`, since a name can be different files in different folders), 6,017 tiles, 5,029 different;
  340 tiles appear in more than one map (variants of a screen). Each map is upscaled whole (256-texel pieces with 32
  of overlap), so the variants' pictures of a shared tile differ slightly at the edges: the game now prefers the map
  that has the most of the 12 tile slots (the one on screen), then the nearest palette.
- Look: the large model (`RealESRGAN_x4plus`) with the texture step (`grain`, amount 0.7), as recommended to the
  user after the samples.
- `native_play.py` (play_dw1.bat) passes `--hd-pack work/out/hd/pack` when it exists; `DW1_HD_DEBUG=1` logs each
  tile slot the pack has no picture for.
- Run times: the GPU took 19 minutes for all 241 maps (about 5 s a screen, the GPU at 100 %), the texture step 2.3
  minutes (8 processes), cutting into tiles 1.3 minutes (12 processes). Pack: 6,017 tiles, 2.1 GB, in
  `work/out/hd/pack` (ignored); the whole-screen model output stays in `work/out/hd/x4_all` (2.0 GB) for variants.
- Verified: a tour of all 255 screen entries with the pack and `DW1_HD_DEBUG=1` (native_tour.py now passes extra
  options after `--`): on all 242 screens that have map files, every tile in VRAM found its picture; no picture
  failed to load. The 13 entries without map files crash on the test warp, as in every tour before (not real
  screens). The log was checked with a negative test (the 4-screen sample pack on Overdell Cemetery: 12 tiles
  reported). Loading a screen's 12 pictures took 31 ms median, 43 ms at the 90th percentile, 83 ms at most, with 8
  game instances running side by side. Comparison pictures of the 7 scenes at 3x and 4x in `work/out/hd/final_3x`,
  `final_4x`. 8 random-play sessions of 30,000 VBlanks at 3x with warps every 1,500, clean. The play launcher's
  command checked in a dry run (`--hd-pack work/out/hd/pack` added).
- Left: overlay images that are not cut-outs of the background (flames, water, other animated parts) keep the smooth
  filter; they come from the .MAP files' images and could be upscaled the same way.
- Flicker on the Underground Pond (screen 28, found by matching the user's screenshot against all 241 backgrounds):
  the tunnel wall in front of the characters is a 255 x 150 map overlay of its own art (a cave wall drawn darker
  than the background behind it). The cut-out test judged it each frame on its visible part and found 54-56 % of
  its blocks alike, near the 60 % threshold, so at some camera positions it was taken for a cut-out (drawn with the
  upscaled background under it) and at others not (its own, smooth-filtered art): two pictures alternating. Real
  cut-outs on 8 screens measure differently: inside their silhouette (8 x 8 blocks with all texels set) no block is
  off by more than 4 of 31 in any channel; the wall had 175 of 576. Now: (1) a cut-out also needs at most 1 in 50
  inner blocks off by more than 4; (2) each overlay picture (texture rect and palette) keeps its decision and is
  judged again only on a bigger view (`CutMemo`; dropped when the map images in VRAM change); (3) overlays with art
  of their own no longer take the tile's colour at single texels that happen to match (that mixed two pictures
  pixel by pixel). Verified: the wall stays its own picture on a walk down the path and back (283 frames, no
  flicker); the cut-out decisions on 7 other screens are unchanged; the 7 comparison scenes' game area differs in at
  most 0.007 % of pixels. `DW1_HD_DEBUG=2` logs every overlay decision every frame, with the inner-block counts.

**Test menu (2026-10-14).** The user asked for the PCSX-Redux test windows' features in the PC build (give items to
evolve into the new Digimon, change stats, an evolution check, instant death). F1 (gamepad: L3+R3) opens a menu over
the picture; the game waits in `Host_WaitVBlank` between two frames while it is open, and the clock restarts after it
so the pause is not caught up; the game's buttons are ignored until all are released after closing.
- `host/devmenu.c`: four pages drawn with SDL's built-in 8x8 text (`SDL_RenderDebugText`, scaled to 2x in the 960 x
  720 window): Items (the evolution items, or every item with A; each evolution item labelled with the Digimon it
  gives in this build), Partner (HP, MP, offense, defense, speed, brains, weight, care mistakes, discipline,
  happiness, battles, evolution timer, lifetime, age, tiredness, virus bar; full heal), Evolution (the check's
  current result, "evolve now if the requirements are met", "evolve into" any partner type, die of old age with a
  second Enter to confirm), World (bits, clock).
- `game/devmenu_game.c`: everything through the game's own data and functions: `giveItem`, `ITEM_FUNCTIONS` and
  `EVOLUTION_ITEM_TARGET` (the item labels: `handleEvoItems`' mapping), `DIGIMON_NAME`, the four
  `get*EvolutionTarget` functions for the preview (`getFreshEvolutionTarget` clears the timer: saved and put back),
  `EVOLUTION_TARGET` + state 13 for "evolve into" (as an item does), `advanceToTime` for the clock. The evolution
  check runs every frame in the field once the timer reaches the level's hours (6, 24, 72, 144; partner_impl.c), so
  "evolve now" raises the timer; it and "die" also end the hour after an evolution that blocks both (the user's save
  was in it: both waited until 09:00 in the first test). Partner types offered: 1..65 with a model (not the cut
  WereGarurumon) and the mod's 180+.
- Verified (test option `--menu N:KEYS` presses keys in the menu and saves the window, menu included, as
  menu_<N>.png): all four pages drawn; evolve into Greymon; evolve now (stats raised in the menu; the preview said
  Monochromon, and it evolved into Monochromon); die (death scene at once, reborn with lifetime 360); clock +2 h;
  bits; an evolution item given from the menu and used through the game's own item menu evolved Agumon into Gazimon,
  as labelled (the game's item description still says "Birdramon": the evo-item test mode re-targets items without
  their texts); the vanilla build labels Grey Claws -> Greymon; 8 random-play sessions with the menu code in, clean.
  The gamepad controls are untested (no gamepad in the tests).

**Unset locals, the rest of the list (2026-10-14).** All 50 of gcc's `-Wmaybe-uninitialized` reports are now
triaged (the PS1 code reads a register where the C reads a stack word). One fixed, the rest cannot matter with the
game's data (checked in the code; "data" means the game's own tables or scripts, not checked value by value unless
said):
- Fixed: `BTL_startQueuedMove`, `STD_startQueuedMove`, `VS_startFighterMove` (battle, arena, Battle Mode): when a
  finisher's charge-up ends the move is started with `tech` unset; the PS1 uses the caller's `s3` for
  `MOVE_DATA[tech].unk3 & 2` (a short flee block), the PC read any stack word as an index. Now the queued move itself
  (deterministic, in range); a deviation from the PS1 only in that flag.
- Every path sets it, or the unset path is never taken: `battle_ui.c` chance (stats 0..5), `btl.c` slot (there is
  always an enemy), `evolution.c` highestStat, `game_menu.c` m (`renderFeedingItem` only runs as instance 0) and clut
  (move specials 0..6), `item.c` amount (only items 0x0B and 0x0C use `handleRestore`), `map.c` index, `model.c` p
  (types 0..3), `battle_setup.c` result (read only when it was just set), the three effect overlays' entity (the
  search always finds one), stun `scale/value/cy` (states 0..2 only), `vecmath.c` value (one of four branches always
  holds), `trn2_hud.c` t/result (the result is overwritten on the next line), `std_main.c` d (bracket matches 0..6),
  `std_setup.c` div/mul (arena opponents are levels 3..5), `evl.c` moveBase (specials 0..6).
- Script values: `scriptCompareValue` ops 6 and 7 and the matching `cond` switch: a scan of all scripts with
  `dw1_script_disasm.py` found them only inside text bytes misread as code (scripts 7, 230, 238, 246, 254), never in
  a real condition. `scriptStatPointer`: all 23 stat ids have a case. `scriptMoveTick` done: all movement types.
- Data-dependent, left as on the PS1 (garbage in, garbage out on both): the effect overlays' particle f0/f1 (emitter
  types 0..3 from the tech scripts; not checked script by script), `tamer.c` entityId (a script naming an NPC that
  is not there), `kar.c` stone (an opponent shot with no stone left), the VS name glyph (a character missing from
  the VS font repeats the previous one), `vs_intro.c` prev (the first frame's button edge), `script_textbox.c` adv
  (a line starting with a full-width space).

**Upscaled overlay pieces, colour fix, item texts (2026-10-14).**
- Overlay pieces: `work/tools/hd_pieces.py` rebuilds each map's images (8- and 4-bit TIMs in the .MAP) in a VRAM copy
  and cuts out every piece the map's objects draw (`loadMapObjects`: texture rect, palette: -1 the map palette, < 16
  a 4-bit CLUT row at y 486, else the CLUT at y clut + 468; the rect a texel short at a page edge, as
  `buildMapOverlayPrim` draws it). 214 maps, 8,546 different pieces (piece + palette); each upscaled on its own with
  8 texels of edge (atlas neighbours would bleed in), empty texels filled from their neighbours first. GPU: 15
  minutes with `--sizes-vary` (cudnn's per-size tuning made it 1 s a piece, 513 a minute without). Pack: "P <hash>
  <map> <name>" lines, `<map>/<name>.png` and `.pal`.
- `sdk/gpu_hd.c`: a piece is found by the FNV-1a hash of its width, height and texel values in VRAM the first time
  an overlay draws it, preferring the map on screen; its picture is pasted into the page copy, recoloured for the
  current palette (the tiles' code, now for any rect and 16- or 256-colour palettes), and pasted again when the page
  is rebuilt; new map images drop the notes. Verified: a tour of all screens found the picture for 4,663 piece
  draws, 5 not (four of 7..16 texels, one 128 x 64), no load failures; loading costs up to 46 ms on a screen's first
  frame (inside the sweep), 1..2 ms when an animation frame first shows; the Underground Pond wall and File City's
  torch flame upscaled; 8 random-play sessions clean.
- Colour: the model darkens dark, textured art (3 % over the backgrounds on average, up to 17 %: Underground Pond's
  wall, MGEN10). `hd_upscale.py grain --restore 1.5` puts the source's local colour back (blurred over 1.5 source
  texels, applied as a difference): every map within 0.2 % of the original's brightness. Backgrounds and pieces are
  packed from this output.
- Item texts: with `--evo-item-test`, `g3_patch_sources.py` also sets the descriptions of items 0x47..0x59 to
  "Digivolve to <new Digimon>!" (ITEM_DESCS entries are in item order, NULL entries included). Disc rebuilt (backup in
  `work/out/backup_g3_wipe_20261014/`; the patch differs only in those 19 texts); Flamingwing shows "Digivolve to
  Gazimon!" in game.
- A Python 3.14 without Pillow and numpy is now first on PATH; the tools that need them run with the Python 3.11 at
  `%LOCALAPPDATA%\Microsoft\WindowsApps\python.exe` (play_dw1.bat's native_play.py needs neither).

**Even frame pacing (2026-10-14).** The player reported the game felt low on frames.
- Measured: `DW1_PROFILE=1` now also prints the game's frames per second, late frames, the HD threads' share and, in a
  window, the pictures shown per second with the gaps over 58 ms (3.5 VBlanks). In a 4x window with random play the
  game held 20 frames a second (the PS1's rate: `VSync(3)`), but the pictures reached the screen unevenly: 24..35
  gaps over 58 ms every 10 s. The HD queue was drawn only at the next flip (`GsSwapDispBuff`), after the VBlank the
  game had waited for, and shown at the VBlank after that; presenting took 19..27 % of the time.
- Fix: `VSync` draws the queued frame while the game waits (`GpuHd_Sync`); `GsSwapDispBuff` and `DrawOTag` show a new
  picture right after the flip (`Host_PresentChanged`), and `GpuHd_Display` remembers the display area so drawing
  the next frame into the other buffer no longer counts as a new picture; the 32-bit conversion runs on the drawing
  threads. After: 0..3 gaps over 58 ms per 10 s, each no longer than that window's longest game frame (a load);
  presenting 4..9 %. 78 of 80 tour shots (screens 0..39, 4x) are identical to the old build's.
- Screen 21 (MIHA03) shows a scrambled background at 1x and 4x in the old build too, the same picture every run; with
  the change it varies with the thread count. Not looked into yet (the map's TIM and palette headers look like its
  neighbours'); the HD queue reads textures and palettes from the 1x VRAM when it is drawn, so something on that
  screen changes VRAM between queueing and drawing (inferred).
- `--threads N` (test option) caps the HD drawing threads; `native_monkey.py --threads N` passes it on.
- More than 20 pictures a second needs in-between pictures. Research (read-only, not built): the field and battle
  camera are fixed per map and the 2D scroll is `cameraX/Y` + `DRAWING_OFFSET`; model animation is a constant step per
  tick (anim.c `tickMomentum`), so in-betweens can blend each bone's values between two ticks and re-render only the
  Digimon models (`renderDigimon`) with the other packets of the frame copied. `renderMap`, fades, UI boxes, damage
  numbers and the clock change state when they render, so `renderObjects` cannot simply run again. The double buffer
  already shows a frame one tick late, so the in-betweens add no delay. Estimated 700..1000 lines; first step: the
  field's models and scroll only, checked by t = 0 and t = 1 matching the real frames.

**Fifth egg in the port (2026-10-14).** The mod's G8 (NOTES §22–23) needs nothing new in the port. Test menu: the
evolution preview now asks `getFreshEvolutionTarget` for any Fresh (a new exact fix gives its result a -1 default:
the PS1 returns a register for types it does not list). Builds whose name does not start with `g3` need `--ps1-elf`
(native_build picks the g3 ELF by name); copy the ELF out of `work/dw1/build/us_g3` first, every g3_build run shares it.
