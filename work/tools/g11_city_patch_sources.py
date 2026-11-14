# G11: File City's corruption in the game code: as the Battle Tower's floors are beaten its Fresh residents become Kuramon, its In-Training residents Tsumemon, its Rookie residents Keramon (the line's restage, 2026-11-12; before: Fresh Tsumemon, In-Training Keramon), and its outdoor screens look like night by day and play Overdell's music, until Diaboromon is beaten.
#   python g11_city_patch_sources.py <dw1 decomp root> <species.json> [--fresh-triggers 790]
#       [--training-triggers 793] [--dark-triggers 793] [--gloom-triggers 796] [--end-trigger 789] [--city-bgm 0x1C]
#       [--dark-bgm 0x05] [--rookie-triggers 796] [--slow-turn 121:0x20] [--tsumemon-types 16] [--keramon-types 140] [--npc-scale 121:0.8]
#       [--fountain-strength strong]
# Applies after G9 (needs DW12_MAP_VARIANT_SCREEN, the screen loadMap is loading: set before the map's NPC records are
# read, while CURRENT_SCREEN is still the old screen; the map head's ops run after loadMap, so they see the same id).
# Triggers: the Battle Tower's floor N beaten sets 790 + N - 1 (work/maps/TOWER.dws; the floors open in order, so
# one trigger stands for "at least N wins"); the user's thresholds of 2026-10-20 (in step with the crater's looks at
# 4 / 7 / 10 wins; the crater's visions, triggers 780-783, no longer gate the city): 1 win (790) babies, 4 wins
# (793) In-Training residents and the night look, 7 wins (796) Overdell's music and the mist (the "gloom", the user's
# split of 2026-10-20); 789 = Diaboromon beaten
# (DATAARENA.dws): from then on the city is itself again. Each effect has its own trigger list (any one set turns it
# on):
#   types (map.c dw12CityType): a Fresh resident (Botamon, Punimon, Poyomon, Yuramon) is loaded as Tsumemon, an
#     In-Training one (Koromon, Tsunomon, Tokomon, Tanemon) as Keramon; the user's additions of 2026-10-20: the
#     market's Tsunomon (record 4, by the fountain: --tsumemon-types) is Tsumemon from the Fresh triggers (1 win) until
#     he is Keramon (4 wins), and the market's Elecmon (type 140, record 5, a night visitor once he has joined:
#     --keramon-types; no other File City screen has him) is Keramon from the In-Training triggers (4 wins). Types are
#     swapped where loadMapDigimon (overworld.c) reads the
#     NPC records into MAP_DIGIMON_TABLE, and the type operand of the script ops LOAD_DIGIMON, SET_DIGIMON and
#     UNLOAD_DIGIMON (script_interp.c), so SET_DIGIMON's record check (typeId == type) and the unload's lookup in
#     LOADED_DIGIMON_MODELS still match. Several residents that become one type share its model (NPC_MODELS'
#     useCount), so a screen never needs more NPC model slots than before. Talk scripts, stats and the records'
#     script ids stay the residents' own.
#   dark (--dark-triggers: from 4 wins on, the user's choice of 2026-10-20; it was the visions 781-783 before):
#     on File City's outdoor screens updateTimeOfDay loads
#     the night palette and night lights for the day hours (dusk stays dusk, night stays night), renderMap's 6:00
#     change goes to night instead of day (a no-op: it already is night), and the 16:00 change to dusk starts from the
#     night palette and puts the red light back when the screen shows night by day (DW12_CITY_NIGHT_BY_DAY: a trigger
#     set on a city screen leaves that screen's look as it is until the next screen load).
#     HOUR and every schedule stay the real ones (map heads read pstat 0x6B). Indoor screens (MAP_ENTRIES flags 0x40)
#     have no times of day and stay as they are. Characters are lit by the same updateTimeOfDay / transition lights
#     (LIGHT_DATA from MAP_LIGHTS); nothing else in the game picks colours or lights by the hour.
#   gloom (--gloom-triggers; dw12CityGloom, which g11_mist_patch_sources.py's mist also reads): music: on File City's
#     screens playBGM (every SET_BGM, and the replays after battles and
#     the jukebox) plays Overdell's font (--dark-bgm; its map heads' SET_BGM 0x05) for File City's (--city-bgm, 0x1C).
#     The day / night variant is still chosen by the hour (handleMusicOverride). The screen's MAP_ENTRIES "music" bits
#     (flags & 0x1F) are its sound effect bank (loadMapSounds), not its music.
#   size (--npc-scale TYPE:SCALE, the user's "size him down a bit" of 2026-10-20 for the plaza's Cherrymon): an NPC of
#     that type set up on a File City screen (initializeDigimonObject, model.c) gets his root bone scaled (as retail
#     Meteormon's 0x1800 everywhere), and the type's DIGIMON_DATA radius and height (collision, talk distance, shadow)
#     scaled with him (dw12CityScale keeps the retail values and puts them back when the type is set up anywhere else:
#     Cherrymon in Misty Trees); renderDigimon divides the scale back out of the matrix it lights him with
#     (GsSetLightMatrix multiplies the light directions by it: a 0.8 root would light him at 0.8).
#   slow turn (--slow-turn TYPE:SPEED, the user's choice of 2026-10-20 for the plaza's Cherrymon): an NPC of that type
#     that turns to watch the Tamer (follow mode 2 / 11: NPCEntityTickLookingAtTamer) turns SPEED units a tick instead
#     of 0x71 (4096 a full turn) on File City's screens until 789, so he turns about 3.5 times slower and follows the
#     Tamer with a lag; that type elsewhere (Cherrymon in Misty Trees, an enemy) keeps the game's speed.
#   fountain (with the dark triggers, the user's choice of 2026-10-20; "I dont see a difference in the fountain. Make
#     it darker."): the market's fountain (screens 180-203, shown with trigger 204 and a shop's: map overlay instances
#     0-6, the basin with its still water, opaque 8-bit pieces in the map palette; 7-12 the Tamer's statue on it, with
#     trigger 50; the ripples and jets additive 4-bit 6-frame animations in CLUT row 6, which nothing else there uses;
#     the basin and the statue the same pieces at the same places on all 24 versions) goes dark and murky in two ways:
#     - the jets and ripples: at map load (loadMapObjects, after the map's images are in VRAM) CLUT row 6 is replaced
#       by the retail one with each colour pulled toward a dark grey-teal at its own brightness (the strength's "mix",
#       --fountain-tint) and dimmed ("dim"). The HD port recolours its upscaled overlay pieces for the palette in VRAM.
#     - the basin, its water and the statue: a darkening layer of textured semi-transparent quads (a solid 8 x 8
#       texel block per colour, index 1 / 2, uploaded at map load into texels no market version's sprites use; CLUT
#       rows 11 (the night colours: the dark look by day and real night) and 12 (dusk, 16:00-19:59) with the
#       strength's colours): trapezoid strips (4 picture rows each) made here from the retail pieces, one pixel in
#       from their edge: the basin's silhouette with the "base" colour subtracted, then its still water averaged 50 /
#       50 with the "water" colour (murky: cloudier and greyer, not just blacker; drawn after the subtraction), and
#       for trigger 50 the statue's silhouette with "base" subtracted. renderMapOverlays sorts the basin's quads at
#       the depth of world point (20, -50, -180) and the statue's at (20, -250, -180), as calcMapObjectOrder sorts a
#       piece there: the basin's pieces sit at (20, 0, -180), the ripples at -100, the statue at -200 and the jets at
#       -300, so the layer comes right after what it darkens and before the ripples, the jets and anyone standing in
#       or by the fountain (the ripples and jets get the darker CLUT row instead).
#       A palette change alone would not do it: the basin is in the map palette (the ground's too), and the HD pack
#       draws its own pictures of those pieces; the layer darkens whatever is drawn there.
#     Two strengths (FOUNTAIN_STRENGTHS, --fountain-strength); the exe carries both (DW12_CITY_FOUNTAIN_STATE[0]: 0
#     medium, 1 strong) for a test to compare.
#   fade (Digimon routines 14 and 15, partner.c callDigimonRoutine): fade.c's fadeToBlack / fadeFromBlack over pstat
#     0xFE frames, for scripts (retail's script fades, CALL_ROUTINE 0x2D / 0x2E, are white only): the plaza's roof
#     watcher vanishes in a black flash (plaza.dws section 0x54).
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_src_edit as G  # noqa: E402
import dw1_script_asm as A  # noqa: E402

a = sys.argv[1:]
G.root = Path(a[0])
species = json.loads(Path(a[1]).read_text(encoding="utf-8"))["species"]
stems = [sp["stem"] for sp in species]
if "TSUM" not in stems or "KERA" not in stems:
    sys.exit("species.json lists no TSUM / KERA: nothing to do")
TSUM, KERA = 181 + stems.index("TSUM"), 181 + stems.index("KERA")   # as g3_patch_sources.py numbers them
# The line's restage (the user, 2026-11-12: "yes, then 7 wins turns rookies into keramon"): with Kuramon in
# species.json the stages follow the line's levels: Fresh residents Kuramon (1 win), In-Training Tsumemon (4 wins),
# Rookie residents Keramon (7 wins). Without it, the old mapping (Fresh Tsumemon, In-Training and Elecmon Keramon).
KURA = 181 + stems.index("KURA") if "KURA" in stems else None
RESTAGED = KURA is not None
FRESH_TO, TRAINING_TO = (KURA, TSUM) if RESTAGED else (TSUM, KERA)


def opt(k, d):
    return int(a[a.index(k) + 1], 0) if k in a else d


def opt_list(k, d):
    return [int(x, 0) for x in a[a.index(k) + 1].split(",")] if k in a else d


FRESH_TRIGGERS = opt_list("--fresh-triggers", [790])         # 1 tower win
TRAINING_TRIGGERS = opt_list("--training-triggers", [793])   # 4 tower wins
ROOKIE_TRIGGERS = opt_list("--rookie-triggers", [796])       # 7 tower wins (the restage: Rookie residents)
DARK_TRIGGERS = opt_list("--dark-triggers", [793])           # 4 wins: night by day
GLOOM_TRIGGERS = opt_list("--gloom-triggers", [796])         # 7 wins: Overdell's music, the mist
END = opt("--end-trigger", 789)
CITY_BGM, DARK_BGM = opt("--city-bgm", 0x1C), opt("--dark-bgm", 0x05)
# The fountain's two strengths (the user picks one of them): the jets' CLUT row ("dim", "mix" toward the grey-teal),
# and the darkening layer's colours, 8-bit r, g, b (the GPU blends in 5 bits: multiples of 8): "base" subtracted from
# the whole fountain, "water" the murky grey-teal its water is averaged with, for the night colours and for dusk.
# Picked from mock-ups on the user's dusk screenshot and a night one and from game shots (work/out/city_corruption/step6).
FOUNTAIN_STRENGTHS = {
    "medium": {"dim": 0.40, "mix": 0.80, "night": ((24, 16, 16), (40, 56, 56)), "dusk": ((48, 40, 32), (64, 76, 76))},
    "strong": {"dim": 0.30, "mix": 0.90, "night": ((40, 32, 32), (24, 36, 36)), "dusk": ((80, 72, 64), (40, 52, 52))},
}
FOUNTAIN_STRENGTH = a[a.index("--fountain-strength") + 1] if "--fountain-strength" in a else "strong"
if FOUNTAIN_STRENGTH not in FOUNTAIN_STRENGTHS:
    sys.exit(f"--fountain-strength: one of {', '.join(FOUNTAIN_STRENGTHS)}")
FOUNTAIN_TINT = ([float(x) for x in a[a.index("--fountain-tint") + 1].split(",")] if "--fountain-tint" in a
                 else [0.55, 0.85, 0.85])   # a grey-teal (r, g, b shares; its own brightness is kept)
MARKET, FOUNTAIN_ROW = (180, 203), 6
LAYER_NIGHT, LAYER_DUSK = 11, 12          # the darkening layer's CLUT rows (free on all 24 market versions)
LAYER_PAGE, LAYER_U, LAYER_V = 704, 0, 244   # its texel blocks: 4-bit page at VRAM x 704, texels (0-15, 244-251)
LAYER_BASIN, LAYER_STATUE = (20, -50, -180), (20, -250, -180)   # the world points whose depth it takes (header)
STRIP = 4                                 # picture rows per trapezoid strip


def fountain_row(dim, mix):
    """The market's CLUT row 6 (the fountain's) from the retail TWNB01.MAP, and the darkened one."""
    import struct
    data = (G.root / "disks/us/MAP/MAP13/TWNB01.MAP").read_bytes()
    first = struct.unpack_from("<I", data, 0)[0]
    offs = struct.unpack_from(f"<{first // 4}I", data, 0)
    for off in offs[1:-3]:                      # the map's images (TIMs): the first 4-bit one carries the CLUT rows
        magic, flags = struct.unpack_from("<II", data, off)
        if magic == 0x10 and flags & 7 == 0 and flags & 8:
            ln, x, y, w, h = struct.unpack_from("<IHHHH", data, off + 8)
            clut = struct.unpack_from(f"<{w * h}H", data, off + 20)
            row = list(clut[16 * FOUNTAIN_ROW:16 * FOUNTAIN_ROW + 16])
            break
    else:
        sys.exit("TWNB01.MAP: no 4-bit image with CLUT rows")
    lt = 0.30 * FOUNTAIN_TINT[0] + 0.59 * FOUNTAIN_TINT[1] + 0.11 * FOUNTAIN_TINT[2]
    dark = []
    for c in row:
        if c & 0x7FFF == 0:
            dark.append(c)
            continue
        rgb = [c & 31, (c >> 5) & 31, (c >> 10) & 31]
        lum = 0.30 * rgb[0] + 0.59 * rgb[1] + 0.11 * rgb[2]
        new = [min(31, int(dim * ((1 - mix) * v + mix * lum * t / lt) + 0.5))
               for v, t in zip(rgb, FOUNTAIN_TINT)]
        dark.append((c & 0x8000) | new[2] << 10 | new[1] << 5 | new[0])
    return row, dark


def fountain_pieces():
    """The fountain's opaque texels in picture pixels from the retail TWNB01 (the same pieces at the same places on
    all 24 versions): (basin {(x, y): (r, g, b)} of instances 0-6, statue {(x, y)} of instances 7-12)."""
    sys.path.insert(0, str(Path(__file__).parent))
    import dw1_map as M
    from tim import Tim
    base = G.root / "disks/us/MAP/MAP13/TWNB01"
    scr, images, bg, coll = M.decode_map(Path(str(base) + ".MAP").read_bytes(), Path(str(base) + ".TFS").read_bytes())
    words, pal = {}, None
    for name in scr["images"]:
        t, _ = Tim.parse(images[name], 0)
        x, y, w, h = t.image_rect
        for r in range(h):
            for c in range(w):
                words[(x + c, y + r)] = t.image[(r * w + c) * 2] | t.image[(r * w + c) * 2 + 1] << 8
        if t.pmode == 1 and t.clut_rect and t.clut_rect[1] == 480 and pal is None:
            pal = [t.clut[2 * i] | t.clut[2 * i + 1] << 8 for i in range(256)]
    o = scr["objects"]
    basin, statue = {}, set()
    for k in range(13):
        inst = o["instances"][k]
        sp = o["sprites"][inst["frames"][0]]
        if sp["clut"] != -1:
            sys.exit(f"TWNB01: fountain piece {k} is not 8-bit")
        for v in range(sp["height"]):
            for u in range(sp["width"]):
                tu, tv = (sp["tex_x"] % 256 + u) & 255, (sp["tex_y"] % 256 + v) & 255
                word = words[(384 + (sp["tex_x"] // 256) * 128 + tu // 2, tv)]
                c = pal[(word >> (8 * (tu & 1))) & 0xFF]
                if c == 0:
                    continue
                at = (inst["x"] + u, inst["y"] + v)
                if k < 7:
                    basin[at] = M.ps1_rgb(c)
                else:
                    statue.add(at)
    return basin, statue


def fountain_quads():
    """The darkening layer: (the basin's quads, the statue's quads), each [(x0, y0, x1, y1, x2, y2, x3, y3, colour)]:
    trapezoid strips one pixel in from the pieces' edge: the basin's silhouette (colour 1), its water (colour 2), the
    statue's silhouette (colour 1)."""
    basin, statue = fountain_pieces()
    blue = [p for p, (r, g, b) in basin.items() if b > r + 25 and b > g + 5]     # the still water (stone: grey)
    x0, x1 = min(x for x, _ in blue), max(x for x, _ in blue)
    y0, y1 = min(y for _, y in blue), max(y for _, y in blue)
    cx, cy, ax, ay = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2 + 0.5, (y1 - y0) / 2 + 0.5
    water = {p for p in basin if ((p[0] - cx) / ax) ** 2 + ((p[1] - cy) / ay) ** 2 <= 1.0}

    def inner(m):     # one pixel in from the outer edge: no spill onto the ground around it
        return {(x, y) for (x, y) in m if all((x + dx, y + dy) in m for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))}

    def spans(rows, y):
        out = []
        for x in sorted(rows.get(y, ())):
            if out and out[-1][1] == x:
                out[-1][1] = x + 1
            else:
                out.append([x, x + 1])
        return out

    def strips(m, colour):
        rows = {}
        for x, y in m:
            rows.setdefault(y, []).append(x)
        quads, y, last_y = [], min(rows), max(rows)
        while y <= last_y:
            last = min(y + STRIP - 1, last_y)
            sp = [spans(rows, yy) for yy in range(y, last + 1)]
            n = len(sp[0])
            if n and all(len(r) == n for r in sp) and all(sp[k][i][0] < sp[k + 1][i][1] and sp[k + 1][i][0] < sp[k][i][1]
                                                       for k in range(len(sp) - 1) for i in range(n)):
                for i in range(n):
                    t, b = sp[0][i], sp[-1][i]
                    quads.append((t[0], y, t[1], y, b[0], last + 1, b[1], last + 1, colour))
            else:
                for k, r in enumerate(sp):
                    for a0, a1 in r:
                        quads.append((a0, y + k, a1, y + k, a0, y + k + 1, a1, y + k + 1, colour))
            y = last + 1
        return quads

    plain = inner(set(basin))
    return strips(plain, 1) + strips(water & plain, 2), strips(inner(statue), 1)


def rgb15(c, semi=True):
    r, g, b = (min(31, (v + 4) // 8) for v in c)
    return (0x8000 if semi else 0) | b << 10 | g << 5 | r


SLOW_TYPE, SLOW_SPEED = ([int(x, 0) for x in a[a.index("--slow-turn") + 1].split(":")] if "--slow-turn" in a
                         else [121, 0x20])   # Cherrymon
# before the restage: the market's Tsunomon was Tsumemon from 1 win (Keramon from 4), the market's Elecmon (NPC type
# 140) Keramon from 4 wins. Restaged, both follow their levels (Tsunomon an In-Training, Elecmon a Rookie).
TSUMEMON_TYPES = opt_list("--tsumemon-types", [] if RESTAGED else [16])
KERAMON_TYPES = opt_list("--keramon-types", [] if RESTAGED else [140])
SCALE_TYPE, SCALE = ((int(a[a.index("--npc-scale") + 1].split(":")[0], 0), float(a[a.index("--npc-scale") + 1].split(":")[1]))
                     if "--npc-scale" in a else (121, 0.8))   # Cherrymon at 0.8
SCALE_FX = round(SCALE * 0x1000)
# The retail Fresh and In-Training types. File City's NPC records and map heads (every screen below, retail and mod)
# use Botamon 1, Punimon 15, Poyomon 29, Yuramon 43 and Tsunomon 16, Tokomon 30, Tanemon 44; Koromon (2) lives
# nowhere there and is listed for completeness.
FRESH = [1, 15, 29, 43]       # Botamon, Punimon, Poyomon, Yuramon
TRAINING = [2, 16, 30, 44]    # Koromon, Tsunomon, Tokomon, Tanemon
# The Rookie residents (restaged: Keramon from 7 wins): the partner Rookies and their story-NPC copies (DIGIMON_DATA level
# 3); File City's records and map heads use Betamon 128, Gabumon 139, Elecmon 140, Patamon 151, Kunemon 152, Biyomon
# 163, Palmon 164, Penguinmon 176 and Agumon 3 (the opening). The wild Rookies (types 67-113, 125) live nowhere there.
# Keramon (Patamon's slot layout) lacks slots 0x1C-0x1E that some of them have; the only File City script that plays
# one on a Rookie is the Item Shop clerk's pose (script 176: PLAY_ANIMATION 0x1C, no wait): a missing slot leaves the
# idle playing (startAnimation returns), so nothing waits on it.
# Gabumon (17, and the story copy 139 in the Treasure Hunt room, screen 209) never: he becomes the Library's librarian
# (the user, 2026-11-12: "Gabumon must never turn into Keramon").
ROOKIE = ([3, 4, 18, 31, 32, 45, 46, 57, 128, 140, 151, 152, 163, 164, 176] if RESTAGED else [])
# While they are Keramon they only say "..." (the user, 2026-11-12: "Keramon could just say '...'"): a plain TEXT box
# whose speaker is an NPC of type Keramon on File City's screens with the Rookie triggers set shows "..." instead
# (script_interp.c, SHOW_TEXTBOX: the box is built from the script's text as before, which moves the script on, then
# rebuilt from DW12_CITY_HUSH). Menus (SELECT's lines) and the services behind them are untouched: a shop clerk says
# "..." and his shop opens as before. Only Rookie residents are Keramon on these screens (the In-Training ones are
# Tsumemon since the restage), and the partner never owns a resident's box.
HUSH = A.encode_text("...", "hush") + A.END_TEXT
# Except the market's Elecmon (talk 10 on the market screens): his own Keramon lines ("Where did the lights go?",
# market.dws section 0xA) stay (the user, 2026-11-14: "Where did the lights go is fine").
HUSH_KEEP_OWNER = 0x0A

# File City's screens, chosen by their loading names (MAP_ENTRIES' loadingName -> MAP_NAME_PTR, text/main/map.yaml):
#   FILE_CITY: 168-179 (TWNA02-13: the plaza, one screen per stage of the city's growth), 204 (TWNA01, the plaza),
#     180-203 (TWNB01-24: the market), 236-238 (TEND01, TEND02, TOPN01: plaza screens of story scenes, indoor flags)
#     and the mod's 239 (File City South, loading name 43 too).
#   The city's buildings, named after the building: 205, 206, 218 Jijimon's House, 207 Birdra Transport, 208 and 223
#     Arena Lobby, 209 Treasure Hunt, 211 Item Keeper, 213 Centar Clinic, 214, 215 Restaurant, 216 Item Shop,
#     217 Secret Item Shop, 235 Digimon Curling (all ROOMxx files; each map head plays File City's music 0x1C, and
#     their exits lead to the plaza or the market: 207 and 209 warp to 168+, 208 to 180+, 235 to 208 / 223), and the
#     mod's 240 Triceramon's Shop (its door leads to File City South).
#   Not File City: 210, 212, 219 (MGEN03-05, Mt. Infinity between the rooms), 220-222 and 224-234 (other areas),
#     241 (the Battle Tower), 242 / 243 (the final area).
# Outdoor (MAP_ENTRIES flags without 0x40, so the dark look shows): the plaza, the market, 207 and 239.
SCREENS = (list(range(168, 205)) + [205, 206, 207, 208, 209, 211, 213, 214, 215, 216, 217, 218, 223, 235, 236, 237, 238]
           + [239, 240])


def c_list(v):
    return ", ".join(str(x) for x in v)


SCREEN_ROWS = ",\n".join("\t" + c_list(SCREENS[k:k + 16]) for k in range(0, len(SCREENS), 16))

# The market's digging Drimogemon (the user, 2026-10-26: "The nose of Drimogemon seems to be above the tree"): an NPC
# of this type on these screens while the trigger is set (55 prosperity until the path opens: market.dws) sorts
# DRILL_BIAS ordering-table entries further back (renderDigimon), so the hedge's overlay pieces cover his drill on all
# 24 versions (checked offline: scratchpad v4/sortcheck.py, biascheck.py)
DRILL_TYPE, DRILL_SCREENS, DRILL_TRIGGER, DRILL_BIAS = 158, (180, 203), 718, 12


CODE = f"""/* dw12 G11: File City's corruption (work/tools/g11_city_patch_sources.py). As the Battle Tower's floors are
   beaten (floor N: trigger 790 + N - 1) and until Diaboromon is beaten (trigger {END}), on File City's screens: Fresh residents
   are type {FRESH_TO} (any of triggers {c_list(FRESH_TRIGGERS)}), In-Training residents type {TRAINING_TO} (any of
   {c_list(TRAINING_TRIGGERS)}){f", Rookie residents Keramon (type {KERA}; any of {c_list(ROOKIE_TRIGGERS)})" if ROOKIE else ""}; with any of {c_list(DARK_TRIGGERS)} the outdoor screens look like night by day
   (dusk stays dusk); with any of {c_list(GLOOM_TRIGGERS)} the music is Overdell's (font {DARK_BGM:#04x} for {CITY_BGM:#04x}). The clock and every
   schedule stay as they are. */
uint8_t DW12_CITY_SCREENS[{len(SCREENS)}] = {{
{SCREEN_ROWS}
}};
uint8_t DW12_CITY_FRESH[{len(FRESH)}] = {{ {c_list(FRESH)} }};
uint8_t DW12_CITY_TRAINING[{len(TRAINING + KERAMON_TYPES)}] = {{ {c_list(TRAINING + KERAMON_TYPES)} }}; /* and Elecmon */
uint8_t DW12_CITY_EARLY[{max(len(TSUMEMON_TYPES), 9)}] = {{ {c_list(TSUMEMON_TYPES)} }}; /* Tsumemon from the Fresh triggers */
uint16_t DW12_CITY_FRESH_TRIGGERS[{len(FRESH_TRIGGERS)}] = {{ {c_list(FRESH_TRIGGERS)} }};
uint16_t DW12_CITY_TRAINING_TRIGGERS[{len(TRAINING_TRIGGERS)}] = {{ {c_list(TRAINING_TRIGGERS)} }};
uint8_t DW12_CITY_ROOKIE[{max(len(ROOKIE), 1)}] = {{ {c_list(ROOKIE) or 0} }}; /* the restage: Keramon from the Rookie triggers */
uint16_t DW12_CITY_ROOKIE_TRIGGERS[{len(ROOKIE_TRIGGERS)}] = {{ {c_list(ROOKIE_TRIGGERS)} }};
uint16_t DW12_CITY_DARK_TRIGGERS[{len(DARK_TRIGGERS)}] = {{ {c_list(DARK_TRIGGERS)} }};
uint16_t DW12_CITY_GLOOM_TRIGGERS[{len(GLOOM_TRIGGERS)}] = {{ {c_list(GLOOM_TRIGGERS)} }};
int32_t dw12CityAffected(void);
int32_t dw12CityAny(uint16_t *triggers, int32_t n);

/* 1 when the screen being loaded (or shown) is File City's and Diaboromon is not beaten yet */
int32_t dw12CityAffected(void)
{{
\tint32_t i;

\tfor (i = 0; i < {len(SCREENS)}; i++) {{
\t\tif (DW12_CITY_SCREENS[i] == DW12_MAP_VARIANT_SCREEN) {{
\t\t\treturn isTriggerSet({END}) == 0;
\t\t}}
\t}}
\treturn 0;
}}

/* 1 when any of the n triggers is set */
int32_t dw12CityAny(uint16_t *triggers, int32_t n)
{{
\tint32_t i;

\tfor (i = 0; i < n; i++) {{
\t\tif (isTriggerSet(triggers[i])) {{
\t\t\treturn 1;
\t\t}}
\t}}
\treturn 0;
}}

/* the type a File City resident of this type is loaded as */
int32_t dw12CityType(int32_t type)
{{
\tint32_t i;

\tif (!dw12CityAffected()) {{
\t\treturn type;
\t}}
\tfor (i = 0; i < {len(FRESH)}; i++) {{
\t\tif (type == DW12_CITY_FRESH[i] && dw12CityAny(DW12_CITY_FRESH_TRIGGERS, {len(FRESH_TRIGGERS)})) {{
\t\t\treturn {FRESH_TO};
\t\t}}
\t}}
\tfor (i = 0; i < {len(TRAINING + KERAMON_TYPES)}; i++) {{
\t\tif (type == DW12_CITY_TRAINING[i] && dw12CityAny(DW12_CITY_TRAINING_TRIGGERS, {len(TRAINING_TRIGGERS)})) {{
\t\t\treturn {TRAINING_TO};
\t\t}}
\t}}
\tfor (i = 0; i < {len(ROOKIE)}; i++) {{
\t\tif (type == DW12_CITY_ROOKIE[i] && dw12CityAny(DW12_CITY_ROOKIE_TRIGGERS, {len(ROOKIE_TRIGGERS)})) {{
\t\t\treturn {KERA};
\t\t}}
\t}}
\tfor (i = 0; i < {len(TSUMEMON_TYPES)}; i++) {{
\t\tif (type == DW12_CITY_EARLY[i] && dw12CityAny(DW12_CITY_FRESH_TRIGGERS, {len(FRESH_TRIGGERS)})) {{
\t\t\treturn {TSUM};
\t\t}}
\t}}
\treturn type;
}}

/* "..." in the game's text code, ended as a TEXT op's text (dw1_script_asm.py): what a Rookie resident turned Keramon
   says instead of each of its text boxes */
uint8_t DW12_CITY_HUSH[{len(HUSH)}] = {{ {", ".join(f"0x{x:02x}" for x in HUSH)} }};
uint8_t scriptIdToEntityId(int32_t scriptId);

/* 1 when a text box of this owner (a script's dialogue owner: a talk id below 0xC8) is a Rookie resident's that the
   corruption turned into Keramon (type {KERA}): File City's screens, any of the Rookie triggers, an NPC of that type */
int32_t dw12CityHush(int32_t owner)
{{
\tuint8_t slot;

\tif (owner < 0 || owner >= 0xc8 || {len(ROOKIE)} == 0 || !dw12CityAffected() ||
\t    !dw12CityAny(DW12_CITY_ROOKIE_TRIGGERS, {len(ROOKIE_TRIGGERS)})) {{
\t\treturn 0;
\t}}
\t/* the market's Elecmon keeps his own Keramon lines ("Where did the lights go?") */
\tif (owner == {HUSH_KEEP_OWNER:#04x} && CURRENT_SCREEN >= {MARKET[0]} && CURRENT_SCREEN <= {MARKET[1]}) {{
\t\treturn 0;
\t}}
\tslot = scriptIdToEntityId(owner);
\tif (slot < 2 || slot == 0xff || ENTITY_TABLE[slot] == NULL) {{
\t\treturn 0;
\t}}
\treturn ENTITY_TABLE[slot]->type == {KERA};
}}

/* type {SCALE_TYPE}'s retail radius and height (kept at the first set-up; 0: not yet), the scale in File City (0x1000 = 1)
   (initialized: new .bss is dropped, G7) */
int32_t DW12_CITY_SIZE[4] = {{ 0, 0, {SCALE_FX:#06x}, 0 }};

/* the root-bone scale of an NPC of this type set up now (initializeDigimonObject): type {SCALE_TYPE} smaller on File City's
   screens, his collision / talk radius and height with him; back to retail anywhere else */
int32_t dw12CityScale(int32_t type)
{{
\tif (type != {SCALE_TYPE}) {{
\t\treturn 0x1000;
\t}}
\tif (DW12_CITY_SIZE[0] == 0) {{
\t\tDW12_CITY_SIZE[0] = DIGIMON_DATA[type].radius;
\t\tDW12_CITY_SIZE[1] = DIGIMON_DATA[type].height;
\t}}
\tif (!dw12CityAffected()) {{
\t\tDIGIMON_DATA[type].radius = DW12_CITY_SIZE[0];
\t\tDIGIMON_DATA[type].height = DW12_CITY_SIZE[1];
\t\treturn 0x1000;
\t}}
\tDIGIMON_DATA[type].radius = DW12_CITY_SIZE[0] * DW12_CITY_SIZE[2] / 0x1000;
\tDIGIMON_DATA[type].height = DW12_CITY_SIZE[1] * DW12_CITY_SIZE[2] / 0x1000;
\treturn DW12_CITY_SIZE[2];
}}

/* renderDigimon: the matrix a scaled type-{SCALE_TYPE} NPC is lit with, without his scale (GsSetLightMatrix multiplies the
   light directions by it) */
void dw12CityLight(MATRIX *m, int32_t type, int32_t scale)
{{
\tint32_t i;
\tint32_t j;

\tif (type != {SCALE_TYPE} || scale == 0x1000 || scale <= 0) {{
\t\treturn;
\t}}
\tfor (i = 0; i < 3; i++) {{
\t\tfor (j = 0; j < 3; j++) {{
\t\t\tm->m[i][j] = m->m[i][j] * 0x1000 / scale;
\t\t}}
\t}}
}}

/* renderDigimon: the market's digging Drimogemon (type {DRILL_TYPE}, an NPC on screens {DRILL_SCREENS[0]}-{DRILL_SCREENS[1]} while trigger
   {DRILL_TRIGGER}: market.dws) sorts {DRILL_BIAS} ordering-table entries further back, so the hedge's overlay pieces in front of
   him cover his drill (the arena's hedge piece sorts at 662, his drill at 653-678; the Tamer talking from behind him
   sorts from 684 on: still in front). The OT index is (OTZ - offset) >> 2 (GsSortObject4, shift 2): the table's
   offset goes down by {DRILL_BIAS * 4} for his polygons and back up after them. Initialized: new .bss is dropped (G7). */
int32_t DW12_DRILL_ON = 0;

void dw12DrillBias(int32_t instanceId, int32_t on)
{{
\tif (!on) {{
\t\tif (DW12_DRILL_ON) {{
\t\t\tACTIVE_ORDERING_TABLE->offset += {DRILL_BIAS * 4};
\t\t\tDW12_DRILL_ON = 0;
\t\t}}
\t\treturn;
\t}}
\tif (instanceId < 2 || ENTITY_TABLE[instanceId]->type != {DRILL_TYPE} || CURRENT_SCREEN < {DRILL_SCREENS[0]} ||
\t    CURRENT_SCREEN > {DRILL_SCREENS[1]} || !isTriggerSet({DRILL_TRIGGER}) || DW12_DRILL_ON) {{
\t\treturn;
\t}}
\tACTIVE_ORDERING_TABLE->offset -= {DRILL_BIAS * 4};
\tDW12_DRILL_ON = 1;
}}

/* 1 while the screen shows night for a day hour (updateTimeOfDay, the 6:00 change); 0 otherwise. The 16:00 change
   to dusk blends from what is shown: a trigger set on a city screen (a tower win) leaves its day look until
   the next screen load. Initialized: new .bss is dropped (G7). */
int32_t DW12_CITY_NIGHT_BY_DAY = -1;

/* 1 when File City looks dark: its day hours are drawn and lit as night */
int32_t dw12CityDark(void)
{{
\treturn dw12CityAffected() && dw12CityAny(DW12_CITY_DARK_TRIGGERS, {len(DARK_TRIGGERS)});
}}

/* how far an NPC turns a tick to watch the Tamer: slower for type {SLOW_TYPE} in File City */
int32_t dw12CityTurnSpeed(int32_t type, int32_t speed)
{{
	if (type == {SLOW_TYPE} && dw12CityAffected()) {{
		return {SLOW_SPEED:#04x};
	}}
	return speed;
}}

/* 1 when File City's gloom is on: Overdell's music and the mist (g11_mist_patch_sources.py) */
int32_t dw12CityGloom(void)
{{
\treturn dw12CityAffected() && dw12CityAny(DW12_CITY_GLOOM_TRIGGERS, {len(GLOOM_TRIGGERS)});
}}

/* the music font File City plays (the map heads' SET_BGM) */
int32_t dw12CityBgm(int32_t font)
{{
\tif (font == {CITY_BGM:#04x} && dw12CityGloom()) {{
\t\treturn {DARK_BGM:#04x};
\t}}
\treturn font;
}}

"""
PROTOS = ("int32_t dw12CityType(int32_t type); /* dw12 G11: File City's corruption (map.c) */\n"
          "int32_t dw12CityDark(void);\nint32_t dw12CityGloom(void);\nint32_t dw12CityBgm(int32_t font);\n"
          "int32_t dw12CityTurnSpeed(int32_t type, int32_t speed);\nint32_t dw12CityScale(int32_t type);\n"
          "void dw12CityLight(MATRIX *m, int32_t type, int32_t scale);\n"
          "void dw12DrillBias(int32_t instanceId, int32_t on);\n"
          "int32_t dw12CityHush(int32_t owner);\nextern uint8_t DW12_CITY_HUSH[];\n")


def map_c(s):
    if "int16_t DW12_MAP_VARIANT_SCREEN" not in s:
        sys.exit("map.c has no DW12_MAP_VARIANT_SCREEN: apply G9 (g9_patch_sources.py, with screen variants) first")
    s = G.rep(s, "void loadMap(int16_t mapId);\n",
              "void loadMap(int16_t mapId);\n" + PROTOS + "extern int32_t DW12_CITY_NIGHT_BY_DAY;\n")
    s = G.rep(s, "void loadMap(int16_t mapId)\n{", CODE + "void loadMap(int16_t mapId)\n{")
    # renderMap: the hourly change at 6:00 goes to night on a dark city screen (it already is night: nothing happens)
    s = G.rep(s, "\t\tif (HOUR == 6) {\n\t\t\tinitializeDaytimeTransition(2);\n\t\t}\n",
              "\t\tif (HOUR == 6) {\n"
              "\t\t\tDW12_CITY_NIGHT_BY_DAY = dw12CityDark(); /* dw12 G11: a dark city stays night by day */\n"
              "\t\t\tinitializeDaytimeTransition(DW12_CITY_NIGHT_BY_DAY ? 1 : 2);\n\t\t}\n")
    # updateTimeOfDay: day hours on a dark city screen get the night palette and lights; dusk stays dusk
    s = G.rep(s, "\t\tred = green = 10;\n",
              "\t\tred = green = 10;\n"
              "\t\tDW12_CITY_NIGHT_BY_DAY = (HOUR >= 6) && (HOUR < 16) && dw12CityDark(); /* dw12 G11: dark city */\n")
    s = G.rep(s, "\t\t} else if ((HOUR < 6) || (HOUR >= 20)) {\n\t\t\tLoadClut(MAP_CLUTS[2], 0, 480);\n",
              "\t\t} else if ((HOUR < 6) || (HOUR >= 20) || DW12_CITY_NIGHT_BY_DAY) { /* dw12 G11: night by day */\n"
              "\t\t\tLoadClut(MAP_CLUTS[2], 0, 480);\n")
    # tickDaytimeTransition: the 16:00 change to dusk on a screen shown as night by day comes from night (its palette,
    # and the red light back to full)
    s = G.rep(s, "\t\tif (transition == 0) {\n\t\t\tclutA = (int16_t *)MAP_CLUTS[0];\n\t\t\tclutB = (int16_t *)MAP_CLUTS[1];\n",
              "\t\tif (transition == 0) {\n"
              "\t\t\tclutA = (int16_t *)MAP_CLUTS[DW12_CITY_NIGHT_BY_DAY == 1 ? 2 : 0]; /* dw12 G11: from night */\n"
              "\t\t\tclutB = (int16_t *)MAP_CLUTS[1];\n")
    s = G.rep(s, "\t\t\t\tif (transition == 0) {\n\t\t\t\t\tLIGHT_DATA.light[i].g = MAP_LIGHTS[i].g * 7 / 10;\n",
              "\t\t\t\tif (transition == 0) {\n"
              "\t\t\t\t\tif (DW12_CITY_NIGHT_BY_DAY == 1) {\n"
              "\t\t\t\t\t\tLIGHT_DATA.light[i].r = MAP_LIGHTS[i].r; /* dw12 G11: from night's half red */\n"
              "\t\t\t\t\t}\n"
              "\t\t\t\t\tLIGHT_DATA.light[i].g = MAP_LIGHTS[i].g * 7 / 10;\n")
    return s


def fountain_code():
    """The fountain's C code (overworld.c): both strengths' CLUT rows, the texel blocks, the layer's quads."""
    clut, retail = [], None
    for name in ("medium", "strong"):
        st = FOUNTAIN_STRENGTHS[name]
        retail, jets = fountain_row(st["dim"], st["mix"])
        layer = {}
        for when in ("night", "dusk"):
            b, w = st[when]
            layer[when] = [0, rgb15(b), rgb15(w)] + [0] * 13
        for row in (jets, layer["night"], layer["dusk"]):
            clut += [row[i] | row[i + 1] << 16 for i in range(0, 16, 2)]
    texels = []
    for v in range(8):     # 8 rows of texels 0-15: 0-7 index 1, 8-15 index 2 (4 texels a 16-bit word)
        texels += [0x11111111, 0x22222222]
    plain, statue = fountain_quads()
    q = [v for quad in plain + statue for v in quad]
    rows = ",\n".join("\t" + ", ".join(str(v) for v in q[i:i + 18]) for i in range(0, len(q), 18))
    words = ",\n".join("\t" + ", ".join(f"0x{w:08x}" for w in clut[i:i + 8]) for i in range(0, len(clut), 8))
    pick = list(FOUNTAIN_STRENGTHS).index(FOUNTAIN_STRENGTH)
    bx0 = min(min(qq[0], qq[4]) for qq in plain + statue)
    bx1 = max(max(qq[2], qq[6]) for qq in plain + statue)
    by0 = min(qq[1] for qq in plain + statue)
    by1 = max(qq[5] for qq in plain + statue)
    return f"""/* dw12 G11: the market's fountain goes dark and murky with the city (g11_city_patch_sources.py; screens {MARKET[0]}-{MARKET[1]}).
   Per strength (0 medium, 1 strong): CLUT row {FOUNTAIN_ROW} for the jets and ripples (retail
   {', '.join(f'0x{c:04x}' for c in retail)} pulled toward grey-teal and dimmed), the darkening layer's rows {LAYER_NIGHT} (night colours) and
   {LAYER_DUSK} (dusk): index 1 the colour subtracted from the whole fountain, 2 the one its water is averaged with. */
uint32_t DW12_CITY_FOUNTAIN_CLUT[48] = {{
{words}
}};
uint32_t DW12_CITY_FOUNTAIN_TEXELS[16] = {{ {", ".join(f"0x{w:08x}" for w in texels)} }};
/* the layer's trapezoids in picture pixels (x0, y0, x1, y1 top; x2, y2, x3, y3 bottom; colour 1 subtracted / 2
   averaged): {len(plain)} for the basin, then {len(statue)} for the Tamer's statue on it (trigger 50) */
int16_t DW12_CITY_FOUNTAIN_QUADS[{len(q)}] = {{
{rows}
}};
/* the strength (0 medium, 1 strong), 1 while the layer's art is in VRAM; initialized: new .bss is dropped (G7) */
int32_t DW12_CITY_FOUNTAIN_STATE[4] = {{ {pick}, 0, 0, 0 }};
int32_t dw12CityDark(void); /* (map.c) */
void dw12CityFountain(int32_t mapId);
void dw12RenderFountain(LocalMapObjectInstance *instances, int16_t screenX, int16_t screenY);
int32_t dw12FountainDepth(int32_t y);
void dw12FountainQuads(int32_t first, int32_t count, int32_t depth, int32_t clutY, int32_t dx, int32_t dy);

/* loadMapObjects: on a market screen while the city looks dark, the fountain's CLUT rows and the layer's texels */
void dw12CityFountain(int32_t mapId)
{{
\tRECT rect;
\tint32_t k;

\tDW12_CITY_FOUNTAIN_STATE[1] = 0;
\tif (mapId < {MARKET[0]} || mapId > {MARKET[1]} || !dw12CityDark()) {{
\t\treturn;
\t}}
\tk = DW12_CITY_FOUNTAIN_STATE[0] ? 24 : 0;
\tsetRECT(&rect, {16 * FOUNTAIN_ROW}, 486, 16, 1);
\tLoadImage(&rect, (u_long *)&DW12_CITY_FOUNTAIN_CLUT[k]);
\tDrawSync(0);
\tsetRECT(&rect, {16 * LAYER_NIGHT}, 486, 16, 1);
\tLoadImage(&rect, (u_long *)&DW12_CITY_FOUNTAIN_CLUT[k + 8]);
\tDrawSync(0);
\tsetRECT(&rect, {16 * LAYER_DUSK}, 486, 16, 1);
\tLoadImage(&rect, (u_long *)&DW12_CITY_FOUNTAIN_CLUT[k + 16]);
\tDrawSync(0);
\tsetRECT(&rect, {LAYER_PAGE + LAYER_U // 4}, {LAYER_V}, 4, 8);
\tLoadImage(&rect, (u_long *)DW12_CITY_FOUNTAIN_TEXELS);
\tDrawSync(0);
\tDW12_CITY_FOUNTAIN_STATE[1] = 1;
}}

/* the OT depth of world point (20, y, -180), as calcMapObjectOrder works out a map overlay's */
int32_t dw12FountainDepth(int32_t y)
{{
\tSVECTOR worldPos;
\tSVECTOR screen;
\tint32_t depth;

\tSetRotMatrix(&GsWSMATRIX);
\tSetTransMatrix(&GsWSMATRIX);
\tworldPos.vx = {LAYER_BASIN[0]};
\tworldPos.vy = y;
\tworldPos.vz = {LAYER_BASIN[2]};
\tgte_ldv0(&worldPos);
\tgte_rtps();
\tgte_stsxy(&screen);
\tgte_stszotz(&depth);
\tdepth = depth >> 2;
\tif (depth < 0x23) {{
\t\tdepth = 0x23;
\t}}
\tif (depth >= 0x1000) {{
\t\tdepth = 0xff6;
\t}}
\treturn depth;
}}

/* count of the layer's quads from first, at OT depth: added last to first, so the GPU draws them first to last
   (the subtraction over the whole basin before the water's averaging) */
void dw12FountainQuads(int32_t first, int32_t count, int32_t depth, int32_t clutY, int32_t dx, int32_t dy)
{{
\tPOLY_FT4 *prim;
\tint16_t *q;
\tint32_t i;

\tfor (i = first + count - 1; i >= first; i--) {{
\t\tq = &DW12_CITY_FOUNTAIN_QUADS[i * 9];
\t\tprim = (POLY_FT4 *)GsGetWorkBase();
\t\tSetPolyFT4(prim);
\t\tSetSemiTrans(prim, 1);
\t\tsetRGB0(prim, 128, 128, 128);
\t\tprim->x0 = q[0] + dx;
\t\tprim->y0 = q[1] + dy;
\t\tprim->x1 = q[2] + dx;
\t\tprim->y1 = q[3] + dy;
\t\tprim->x2 = q[4] + dx;
\t\tprim->y2 = q[5] + dy;
\t\tprim->x3 = q[6] + dx;
\t\tprim->y3 = q[7] + dy;
\t\tprim->u0 = prim->u2 = {LAYER_U} + 3 + (q[8] - 1) * 8;
\t\tprim->u1 = prim->u3 = {LAYER_U} + 4 + (q[8] - 1) * 8;
\t\tprim->v0 = prim->v1 = {LAYER_V + 3};
\t\tprim->v2 = prim->v3 = {LAYER_V + 4};
\t\tprim->tpage = GetTPage(0, q[8] == 1 ? 2 : 0, {LAYER_PAGE}, 0); /* 1: subtract, 2: average */
\t\tprim->clut = GetClut(clutY, 486);
\t\tAddPrim(&ACTIVE_ORDERING_TABLE->org[depth], prim); /* dw12 G11: the fountain's darkening */
\t\tprim++;
\t\tGsSetWorkBase((PACKET *)prim);
\t}}
}}

/* renderMapOverlays: the darkening layer over the fountain while it stands (instance 0 shown): the basin's quads at
   the depth of world point (20, {LAYER_BASIN[1]}, -180), right after the basin's pieces; with the Tamer's statue on it
   (instance 7 shown, trigger 50) the statue's at (20, {LAYER_STATUE[1]}, -180), right after the statue */
void dw12RenderFountain(LocalMapObjectInstance *instances, int16_t screenX, int16_t screenY)
{{
\tint32_t dx;
\tint32_t dy;
\tint32_t clutY;

\tif (DW12_CITY_FOUNTAIN_STATE[1] == 0 || CURRENT_SCREEN < {MARKET[0]} || CURRENT_SCREEN > {MARKET[1]} ||
\t    instances[0].flag == 1) {{
\t\treturn;
\t}}
\tif ({bx1} < screenX - 40 || {bx0} > screenX + 360 || {by1} < screenY - 60 || {by0} > screenY + 300) {{
\t\treturn;
\t}}
\tclutY = (HOUR >= 16 && HOUR < 20) ? {16 * LAYER_DUSK} : {16 * LAYER_NIGHT};
\tdx = -160 - (screenX - (160 - DRAWING_OFFSET_X));
\tdy = -120 - (screenY - (120 - DRAWING_OFFSET_Y));
\tdw12FountainQuads(0, {len(plain)}, dw12FountainDepth({LAYER_BASIN[1]}), clutY, dx, dy);
\tif (instances[7].flag != 1) {{
\t\tdw12FountainQuads({len(plain)}, {len(statue)}, dw12FountainDepth({LAYER_STATUE[1]}), clutY, dx, dy);
\t}}
}}

"""


def overworld_c(s):
    s = G.rep(s, "void clearMapObjects(LocalMapObjectInstance *instances)\n{",
              fountain_code() + "void clearMapObjects(LocalMapObjectInstance *instances)\n{")
    s = G.rep(s, "\tobj = mapObjects;\n\tMAP_OBJECT_INSTANCE_COUNT = *data++;\n",
              "\tdw12CityFountain(mapId); /* dw12 G11: the market's fountain */\n"
              "\tobj = mapObjects;\n\tMAP_OBJECT_INSTANCE_COUNT = *data++;\n")
    s = G.rep(s, "\torg = ACTIVE_ORDERING_TABLE->org;\n\tfor (i = 0; i < 188; i++) {\n",
              "\torg = ACTIVE_ORDERING_TABLE->org;\n"
              "\tdw12RenderFountain(instances, screenX, screenY); /* dw12 G11: the market's fountain */\n"
              "\tfor (i = 0; i < 188; i++) {\n")
    head = "void loadMapDigimon(int16_t *data, int16_t mapId)\n{"
    s = G.rep(s, head, "int32_t dw12CityType(int32_t type); /* dw12 G11 (map.c) */\n"
              "int32_t dw12CityTurnSpeed(int32_t type, int32_t speed);\n\n" + head)
    # NPCEntityTickLookingAtTamer: the slow turn (follow modes 2 and 11)
    s = G.rep(s, "\t\t                      &mapDigimon->cwDiff);\n\t\trotateEntity(&entity->posData->rotation,\n"
                 "\t\t             &mapDigimon->targetAngle, &mapDigimon->ccDiff,\n\t\t             &mapDigimon->cwDiff, 0x71);\n"
                 "\t\tif (NPCEntityIsInTrackingRect(mapDigimon, &TAMER_ENTITY.entity.posData->location) == 0) {\n",
              "\t\t                      &mapDigimon->cwDiff);\n\t\trotateEntity(&entity->posData->rotation,\n"
              "\t\t             &mapDigimon->targetAngle, &mapDigimon->ccDiff,\n"
              "\t\t             &mapDigimon->cwDiff, dw12CityTurnSpeed(entity->type, 0x71)); /* dw12 G11: slow turn */\n"
              "\t\tif (NPCEntityIsInTrackingRect(mapDigimon, &TAMER_ENTITY.entity.posData->location) == 0) {\n")
    return G.rep(s, "\t\t\tMAP_DIGIMON_TABLE[i].typeId = *data++;\n",
                 "\t\t\tMAP_DIGIMON_TABLE[i].typeId = dw12CityType(*data++); /* dw12 G11: File City's corruption */\n")


def script_interp_c(s):
    s = G.rep(s, "void loadMap(uint16_t mapId);\n", "void loadMap(uint16_t mapId);\n" + PROTOS)
    note = " /* dw12 G11: File City's corruption */\n"
    s = G.rep(s, "\t\tscriptLoadModel(byteArg1);\n", "\t\tscriptLoadModel(dw12CityType(byteArg1));" + note)
    s = G.rep(s, "\t\tscriptSetDigimon(byteArg1, byteArg2, byteArg3);\n",
              "\t\tscriptSetDigimon(dw12CityType(byteArg1), byteArg2, byteArg3);" + note)
    s = G.rep(s, "\t\tscriptUnloadModel(byteArg1);\n", "\t\tscriptUnloadModel(dw12CityType(byteArg1));" + note)
    # a Rookie resident turned Keramon says "..." (dw12CityHush, map.c): the box is built from the script's text first
    # (that moves the script past it), then again from DW12_CITY_HUSH over it
    s = G.rep(s, "\t\t\tshowTextbox(0, CURRENT_DIALOGUE_OWNER);\n\t\t}\n\t\tlongjmp(SCRIPT_JMP_BUF, 2);\n",
              "\t\t\tshowTextbox(0, CURRENT_DIALOGUE_OWNER);\n"
              "\t\t\tif (dw12CityHush(CURRENT_DIALOGUE_OWNER)) { /* dw12 G11: a Keramon resident only says \"...\" */\n"
              "\t\t\t\tuint8_t *dw12Next = SCRIPT_POINTER;\n\n"
              "\t\t\t\tSCRIPT_POINTER = DW12_CITY_HUSH;\n\t\t\t\tshowTextbox(0, CURRENT_DIALOGUE_OWNER);\n"
              "\t\t\t\tSCRIPT_POINTER = dw12Next;\n\t\t\t}\n\t\t}\n\t\tlongjmp(SCRIPT_JMP_BUF, 2);\n")
    # playBGM: every SET_BGM and the replays of ACTIVE_BGM_FONT (after a won battle, after the jukebox)
    return G.rep(s, "\tfont = bgmId;\n\tif (font == 0xff) {\n\t\tresetBGM();\n\t\treturn;\n\t}\n\n"
                    "\thandleMusicOverride(&font, &variant);\n",
                 "\tfont = bgmId;\n\tif (font == 0xff) {\n\t\tresetBGM();\n\t\treturn;\n\t}\n\n"
                 "\tfont = dw12CityBgm(font);" + note + "\thandleMusicOverride(&font, &variant);\n")


def model_c(s):
    s = G.rep(s, "void renderDigimon(/* int32_t instanceId */);\n",
              "void renderDigimon(/* int32_t instanceId */);\n"
              "int32_t dw12CityScale(int32_t type); /* dw12 G11: File City's corruption (map.c) */\n"
              "void dw12CityLight(MATRIX *m, int32_t type, int32_t scale);\n"
              "void dw12DrillBias(int32_t instanceId, int32_t on);\n")
    # the market's digging Drimogemon sorts further back while his parts are sorted (dw12DrillBias, map.c)
    s = G.rep(s, "\tboneCount = DIGIMON_DATA[ENTITY_TABLE[instanceId]->type].boneCount;\n"
                 "\tfor (i = 0; i < boneCount; pos++, i++) {\n",
              "\tboneCount = DIGIMON_DATA[ENTITY_TABLE[instanceId]->type].boneCount;\n"
              "\tdw12DrillBias(instanceId, 1); /* dw12 G11 */\n"
              "\tfor (i = 0; i < boneCount; pos++, i++) {\n")
    s = G.rep(s, "\t\tGsSortObject4(&pos->obj, ACTIVE_ORDERING_TABLE, 2, getScratchAddr(0));\n\t}\n"
                 "\tif (ENTITY_TABLE[instanceId]->flatSprite != -1) {\n\t\trenderFlatDigimon(ENTITY_TABLE[instanceId]);\n",
              "\t\tGsSortObject4(&pos->obj, ACTIVE_ORDERING_TABLE, 2, getScratchAddr(0));\n\t}\n"
              "\tdw12DrillBias(instanceId, 0); /* dw12 G11 */\n"
              "\tif (ENTITY_TABLE[instanceId]->flatSprite != -1) {\n\t\trenderFlatDigimon(ENTITY_TABLE[instanceId]);\n")
    s = G.rep(s, "\t} else {\n\t\tpos->scale.vx = 0x1000, pos->scale.vy = 0x1000, pos->scale.vz = 0x1000;\n\t}\n"
                 "\tpos->rotation.vx = 0;\n",
              "\t} else {\n\t\tpos->scale.vx = entityType == 0 ? dw12CityScale(type) : 0x1000; /* dw12 G11: size */\n"
              "\t\tpos->scale.vy = pos->scale.vx;\n\t\tpos->scale.vz = pos->scale.vx;\n\t}\n"
              "\tpos->rotation.vx = 0;\n")
    return G.rep(s, "\t\tGsGetLws(pos->obj.coord2, &lw, &ls);\n\t\tGsSetLightMatrix(&lw);\n",
                 "\t\tGsGetLws(pos->obj.coord2, &lw, &ls);\n"
                 "\t\tdw12CityLight(&lw, ENTITY_TABLE[instanceId]->type, ENTITY_TABLE[instanceId]->posData->scale.vx);"
                 " /* dw12 G11 */\n\t\tGsSetLightMatrix(&lw);\n")


# --- Digimon routines 14 and 15: fade to black / back from black over pstat 0xFE frames (the roof watcher's
# vanishing, plaza.dws section 0x54; retail scripts have only the white fades, CALL_ROUTINE 0x2D / 0x2E). fade.c's own
# fadeToBlack (it also stops the game clock and sets FADE_PROTECTION, as a screen change does) and fadeFromBlack; the
# script waits with DELAY.
FADE_ROUTINES = (14, 15)


def partner_c(s):
    anchor = "\tdefault:\n\t\tbreak;\n\t}\n}\n\nint32_t getScriptSyncBit(void)"
    G.rep(s, anchor, anchor)   # exactly once
    at = s.index(anchor)
    end = "" if s[:at].endswith("\t\tbreak;\n") else "\t\tbreak;\n"   # retail's case 10 falls into default
    case = (f"{end}\tcase {FADE_ROUTINES[0]}: /* dw12 G11: fade to black over pstat 0xFE frames (plaza.dws) */\n"
            "\t\tfadeToBlack((int16_t)readPStat(0xfe));\n\t\tbreak;\n"
            f"\tcase {FADE_ROUTINES[1]}: /* dw12 G11: back from black over pstat 0xFE frames */\n"
            "\t\tfadeFromBlack((int16_t)readPStat(0xfe));\n\t\tbreak;\n")
    return s[:at] + case + s[at:]


G.edit("src/main/map.c", map_c)
G.edit("src/main/model.c", model_c)
G.edit("src/main/overworld.c", overworld_c)
G.edit("src/main/script_interp.c", script_interp_c)
G.edit("src/main/partner.c", partner_c)
print(f"G11 city: {len(SCREENS)} File City screens; Fresh -> {FRESH_TO} (triggers {FRESH_TRIGGERS}), In-Training -> "
      f"{TRAINING_TO} ({TRAINING_TRIGGERS})" + (f", Rookie -> {KERA} ({ROOKIE_TRIGGERS})" if ROOKIE else "") + f"; dark look ({DARK_TRIGGERS}); music {CITY_BGM:#04x} -> {DARK_BGM:#04x} and mist "
      f"({GLOOM_TRIGGERS}); "
      f"type {SLOW_TYPE} turns {SLOW_SPEED:#04x} a tick; types {TSUMEMON_TYPES} Tsumemon early, {KERAMON_TYPES} Keramon too; "
      f"type {SCALE_TYPE} at {SCALE} ({SCALE_FX:#06x}); fountain {FOUNTAIN_STRENGTH}; off from trigger {END}")
