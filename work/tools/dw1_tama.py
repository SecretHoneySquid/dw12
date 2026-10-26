# G8 + G10: build TAMA.TMD / TAMA.TIM with six Digi-Eggs (G8's fifth in the egg box; G10's sixth, Tsumemon's secret egg, never in the box) at the retail file sizes, plus a preview PNG.
#   python dw1_tama.py [--src DIR|DISC.bin] [--out DIR] [--preview PNG]
# TAMA.TMD: 24 objects = 4 eggs x 6 parts (prims 0x34 / 0x3C, tpage 0x19, one CLUT row per egg). The eggs' vertices
# and normals are identical, so the new file keeps one shared copy of them.
# - Egg 5 (G8): the striped (orange) egg's prims with CLUT row 497.
# - Egg 6 (G10): its 6 object entries point at egg 5's prims, the same way every egg shares the vertices. Prims of its
#   own (6,288 B) would make the file 42,012 B, more than the retail 38,892 B (19 sectors) and the 38,920 B load buffer
#   DOO2_D_80071EE4. Instead the hatch copies TAMA.TIM row 499 over row 497 in VRAM before it draws egg 6
#   (g10_egg_patch_sources.py), so the shared prims show egg 6's colours.
# 36 objects in 35,724 B, zero-padded to 38,892 B: the file table entry, the sectors and the buffer stay as they are.
# Sharing is safe: GsMapModelingData adds the base to each entry's offsets, and GsLinkObject4 writes the same run
# lengths into shared prims whichever entry links them. The file is read fresh from disc at every death.
# TAMA.TIM: 4-bit, CLUT 16x16 at (128, 488); rows 488-491 egg models, 492-495 icons, 496 cursor, 497-503 zero.
# Egg 5: rows 497 (model) and 498 (icon). Egg 6: row 499 (model only: it is never in the box, so it has no icon).
# Rows 500-503 stay zero.
import colorsys
import math
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_disc  # noqa: E402
from tim import Tim, write_png  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
EGG_ICONS = (0, 2, 3, 1)       # doo2.c: icon picture per slot (u = icon * 32 + 96, v 0)
PATTERN_SLOT = 2               # eggs 5 and 6 use this egg's UVs (orange: the striped egg; its texels use entries 1 and 5)
COLOUR_SLOT = 1                # egg 5 uses this egg's palette ramp, turned to HUE (blue: light to deep)
HUE = 280                      # degrees: violet, well apart from the pink egg (about 330)
RAMP = range(2, 6)             # palette entries of the egg colour (1 is the white, 6-13 the icons' greys)
SHELL = 1                      # palette entry of the shell (cream in every retail egg)
MODEL_ROW, ICON_ROW = 497, 498  # egg 5
EGG6_ROW = 499                 # egg 6's model palette; the hatch copies it over MODEL_ROW (egg 6 shares egg 5's prims)
EGG6_SHELL = (4, 3, 6)         # RGB555 0-31: near-black with a hint of purple (0x0000 would be transparent)
EGG6_STRIPE = (27, 8, 31)      # bright purple (entry 5; entries 2-4 step from the shell to it)
CLUT_X, CLUT_Y = 128, 488
PARTS = 6
EGGS = 4                       # retail eggs
ALL_EGGS = 6                   # eggs in the new file
SHARED_PRIMS = {5: 4}          # egg index -> egg whose prims (and CLUT row) it uses


def clut_id(row):
    return (row << 6) | (CLUT_X >> 4)


def rgb555(rgb):
    r, g, b = rgb
    return r | (g << 5) | (b << 10)


def read_sources(src):
    """(TAMA.TMD, TAMA.TIM) bytes from an extracted disc tree or a raw .bin image."""
    src = Path(src)
    if src.is_dir():
        return (src / "ETCDAT/TAMA.TMD").read_bytes(), (src / "ETCDAT/TAMA.TIM").read_bytes()
    files = dw1_disc.iso_files(src, by_path=True)
    out = []
    with open(src, "rb") as f:
        for name in ("ETCDAT/TAMA.TMD", "ETCDAT/TAMA.TIM"):
            lba, size, _ = files[name]
            out.append(b"".join(dw1_disc.read_sector(f, lba + k) for k in range((size + 2047) // 2048))[:size])
    return tuple(out)


def tmd_table(b):
    """[(vert_off, nverts, norm_off, nnorms, prim_off, nprims, scale)] object table entries (offsets from byte 12)."""
    return [struct.unpack_from("<IIIIIIi", b, 12 + i * 28) for i in range(struct.unpack_from("<I", b, 8)[0])]


def parse_tmd(b):
    """[(verts, normals, prims, nprims)] raw bytes per object, in file order."""
    tid, flags, n = struct.unpack_from("<III", b, 0)
    if tid != 0x41 or flags != 0:
        raise SystemExit(f"unexpected TMD header {tid:#x} {flags}")
    objs = []
    for vt, nv, nt, nn, pt, npr, _ in tmd_table(b):
        p = 12 + pt
        for _ in range(npr):
            p += 4 + b[p + 1] * 4
        objs.append((b[12 + vt:12 + vt + nv * 8], b[12 + nt:12 + nt + nn * 8], b[12 + pt:p], npr))
    return objs


def recolour_prims(prims, clut):
    """The same primitives with every CBA (body offset 2 of the textured 0x34 / 0x3C prims) set to `clut`."""
    out, p = bytearray(prims), 0
    while p < len(out):
        ilen, mode = out[p + 1], out[p + 3]
        if mode not in (0x34, 0x3C):
            raise SystemExit(f"unexpected primitive mode {mode:#x}")
        struct.pack_into("<H", out, p + 6, clut)
        p += 4 + ilen * 4
    return bytes(out)


def build_tmd(objs, size):
    """6 eggs x 6 parts; every egg's part k points at the one shared copy of part k's vertices and normals, and the
    eggs in SHARED_PRIMS point at another egg's prims. Returns (padded file, bytes used)."""
    for e in range(1, EGGS):
        for k in range(PARTS):
            if objs[e * PARTS + k][:2] != objs[k][:2]:
                raise SystemExit(f"egg {e} part {k}: vertices or normals differ from egg 0; sharing would change it")
    eggs = [[o[2:] for o in objs[e * PARTS:(e + 1) * PARTS]] for e in range(EGGS)]
    eggs.append([(recolour_prims(p, clut_id(MODEL_ROW)), n) for p, n in eggs[PATTERN_SLOT]])
    if len(eggs) + len(SHARED_PRIMS) != ALL_EGGS:
        raise SystemExit("egg count mismatch")
    n = ALL_EGGS * PARTS
    prim_off = 28 * n
    vert_off = prim_off + sum(len(p) for egg in eggs for p, _ in egg)
    vpool = b"".join(objs[k][0] for k in range(PARTS))
    norm_off = vert_off + len(vpool)
    npool = b"".join(objs[k][1] for k in range(PARTS))
    voffs, noffs = [], []
    for k in range(PARTS):
        voffs.append(vert_off + sum(len(objs[j][0]) for j in range(k)))
        noffs.append(norm_off + sum(len(objs[j][1]) for j in range(k)))
    prims, at = bytearray(), {}          # (egg, part) -> (prim offset, prim count)
    for e, egg in enumerate(eggs):
        for k, (p, npr) in enumerate(egg):
            at[e, k] = (prim_off + len(prims), npr)
            prims += p
    table = bytearray()
    for e in range(ALL_EGGS):
        for k in range(PARTS):
            po, npr = at[SHARED_PRIMS.get(e, e), k]
            table += struct.pack("<IIIIIIi", voffs[k], len(objs[k][0]) // 8, noffs[k], len(objs[k][1]) // 8, po, npr, 0)
    data = struct.pack("<III", 0x41, 0, n) + table + prims + vpool + npool
    if len(data) > size:
        raise SystemExit(f"new TAMA.TMD is {len(data)} B, more than the original {size} B")
    return data + bytes(size - len(data)), len(data)


def purple(word):
    if word & 0x7FFF == 0:
        return word
    r, g, b = (word & 31) / 31, ((word >> 5) & 31) / 31, ((word >> 10) & 31) / 31
    _, s, v = colorsys.rgb_to_hsv(r, g, b)
    r, g, b = (round(c * 31) for c in colorsys.hsv_to_rgb(HUE / 360, s, v))
    return (word & 0x8000) | r | (g << 5) | (b << 10)


def egg6_row(row):
    """Egg 6's model palette from a retail model row: shell (entry 1) near-black, entries 2-5 stepping from the shell
    colour to the bright purple stripe (5, the entry the striped egg's texels use), the rest as in the retail row."""
    out = list(row)
    out[SHELL] = rgb555(EGG6_SHELL)
    for i in RAMP:
        t = (i - SHELL) / (RAMP[-1] - SHELL)
        out[i] = rgb555(tuple(round(a + (b - a) * t) for a, b in zip(EGG6_SHELL, EGG6_STRIPE)))
    if any(out[i] & 0x7FFF == 0 for i in (SHELL, *RAMP)):
        raise SystemExit("an egg 6 colour is 0x0000 (transparent on the PS1)")
    return out


def build_tim(tim):
    if tim.pmode != 0 or tim.clut_rect != (CLUT_X, CLUT_Y, 16, 16):
        raise SystemExit(f"unexpected TAMA.TIM layout {tim.pmode} {tim.clut_rect}")
    words = list(struct.unpack("<256H", tim.clut))
    for row in (MODEL_ROW, ICON_ROW, EGG6_ROW):
        if any(words[(row - CLUT_Y) * 16:(row - CLUT_Y + 1) * 16]):
            raise SystemExit(f"CLUT row {row} is not empty in the original")

    def row(r):
        return words[(r - CLUT_Y) * 16:(r - CLUT_Y + 1) * 16]

    for dst, src in ((MODEL_ROW, CLUT_Y + COLOUR_SLOT), (ICON_ROW, CLUT_Y + 4 + COLOUR_SLOT)):
        words[(dst - CLUT_Y) * 16:(dst - CLUT_Y + 1) * 16] = [purple(w) if i in RAMP else w
                                                              for i, w in enumerate(row(src))]
    words[(EGG6_ROW - CLUT_Y) * 16:(EGG6_ROW - CLUT_Y + 1) * 16] = egg6_row(row(CLUT_Y + COLOUR_SLOT))
    return Tim(tim.pmode, tim.image_rect, tim.image, tim.clut_rect, struct.pack("<256H", *words), tim.flag_bits)


def render_egg(objs, first, tim, rows, w, h, bg):
    """A rough 3D view of objects first..first+5: orthographic from a little above, simple Gouraud light, every prim
    textured from TAMA.TIM with the palette of its CBA row (`rows` maps a CBA row to the TIM row VRAM holds there)."""
    pix, tw = tim.indices(), tim.width_px
    parts = []
    for o in objs[first:first + PARTS]:
        verts = [struct.unpack_from("<hhh", o[0], i) for i in range(0, len(o[0]), 8)]
        norms = [struct.unpack_from("<hhh", o[1], i) for i in range(0, len(o[1]), 8)]
        parts.append((verts, norms, o[2]))
    a = math.radians(12)
    ca, sa = math.cos(a), math.sin(a)

    def rot(v):                                   # tilt the top towards the viewer (y down, looking along +z)
        x, y, z = v
        return x, y * ca - z * sa, y * sa + z * ca

    light = (-0.45, -0.6, -0.66)
    allv = [rot(v) for verts, _, _ in parts for v in verts]
    x0, x1 = min(v[0] for v in allv), max(v[0] for v in allv)
    y0, y1 = min(v[1] for v in allv), max(v[1] for v in allv)
    s = min((w - 8) / (x1 - x0), (h - 8) / (y1 - y0))
    ox, oy = w / 2 - s * (x0 + x1) / 2, h / 2 - s * (y0 + y1) / 2
    img = [[bg] * w for _ in range(h)]
    zb = [[1e9] * w for _ in range(h)]
    for verts, norms, prims in parts:
        p = 0
        while p < len(prims):
            ilen, mode = prims[p + 1], prims[p + 3]
            body = prims[p + 4:p + 4 + ilen * 4]
            nv = 3 if mode == 0x34 else 4
            uv = [(body[i * 4], body[i * 4 + 1]) for i in range(nv)]
            cba = struct.unpack_from("<H", body, 2)[0]
            pal = tim.palette(rows.get(cba >> 6, cba >> 6) - CLUT_Y)
            words = struct.unpack_from("<16H", tim.clut, (rows.get(cba >> 6, cba >> 6) - CLUT_Y) * 32)
            idx = struct.unpack_from(f"<{nv * 2}H", body, 12 if nv == 3 else 16)
            pts = []
            for i in range(nv):
                n, v = norms[idx[i * 2]], verts[idx[i * 2 + 1]]
                x, y, z = rot(v)
                nx, ny, nz = rot(n)
                ln = math.sqrt(nx * nx + ny * ny + nz * nz) or 1
                lit = min(1.0, 0.5 + 0.65 * max(0.0, (nx * light[0] + ny * light[1] + nz * light[2]) / ln))
                pts.append((ox + s * x, oy + s * y, z, uv[i][0], uv[i][1], lit))
            for tri in ((0, 1, 2), (1, 3, 2))[:nv - 2]:
                A, B, C = (pts[i] for i in tri)
                den = (B[1] - C[1]) * (A[0] - C[0]) + (C[0] - B[0]) * (A[1] - C[1])
                if abs(den) < 1e-9:
                    continue
                for py in range(max(0, int(min(A[1], B[1], C[1]))), min(h, int(max(A[1], B[1], C[1])) + 2)):
                    for px in range(max(0, int(min(A[0], B[0], C[0]))), min(w, int(max(A[0], B[0], C[0])) + 2)):
                        cx, cy = px + 0.5, py + 0.5
                        l1 = ((B[1] - C[1]) * (cx - C[0]) + (C[0] - B[0]) * (cy - C[1])) / den
                        l2 = ((C[1] - A[1]) * (cx - C[0]) + (A[0] - C[0]) * (cy - C[1])) / den
                        l3 = 1 - l1 - l2
                        if min(l1, l2, l3) < -1e-6:
                            continue
                        z = l1 * A[2] + l2 * B[2] + l3 * C[2]
                        if z >= zb[py][px]:
                            continue
                        u = min(255, max(0, int(l1 * A[3] + l2 * B[3] + l3 * C[3])))
                        v = min(tim.height - 1, max(0, int(l1 * A[4] + l2 * B[4] + l3 * C[4])))
                        c = pix[v * tw + u]
                        if words[c] == 0:            # transparent texel
                            continue
                        lit = l1 * A[5] + l2 * B[5] + l3 * C[5]
                        zb[py][px] = z
                        img[py][px] = tuple(min(255, int(ch * lit)) for ch in pal[c][:3])
            p += 4 + ilen * 4
    return img


def preview(tim, tmd, path):
    """Rows: the menu icons (eggs 1-5; egg 6 has none); each egg in 3D (egg 6 with row EGG6_ROW in VRAM at
    MODEL_ROW, as the hatch does); the egg texture (u 0-95) in each egg's model palette; those palettes."""
    w, idx = tim.width_px, tim.indices()
    bg, floor = (48, 48, 56), (196, 172, 140)        # floor: about the sand of the hatch scene
    icon_rows = [CLUT_Y + 4 + s for s in range(EGGS)] + [ICON_ROW, None]
    model_rows = [CLUT_Y + s for s in range(EGGS)] + [MODEL_ROW, EGG6_ROW]
    arts = list(EGG_ICONS) + [EGG_ICONS[PATTERN_SLOT]] * 2
    objs = parse_tmd(tmd)
    cw, eh = ALL_EGGS * 104, 104
    ch = 32 + 8 + eh + 8 + 80 + 8 + 12
    canvas = [[bg] * cw for _ in range(ch)]

    def blit(x0, y0, u, v, sw, sh, row):
        pal = tim.palette(row - CLUT_Y)
        for y in range(sh):
            for x in range(sw):
                c = idx[(v + y) * w + u + x]
                if c:
                    canvas[y0 + y][x0 + x] = pal[c][:3]

    for s in range(ALL_EGGS):
        x0 = s * 104
        if icon_rows[s] is not None:
            blit(x0 + 36, 0, arts[s] * 32 + 96, 0, 32, 32, icon_rows[s])
        img = render_egg(objs, s * PARTS, tim, {MODEL_ROW: EGG6_ROW} if s == 5 else {}, 96, eh, floor)
        for y in range(eh):
            canvas[40 + y][x0 + 4:x0 + 100] = img[y]
        blit(x0 + 4, 40 + eh + 8, 0, 0, 96, 80, model_rows[s])
        pal = tim.palette(model_rows[s] - CLUT_Y)
        for i in range(16):
            for y in range(ch - 12, ch):
                for x in range(x0 + 4 + i * 6, x0 + 9 + i * 6):
                    canvas[y][x] = pal[i][:3]
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    write_png(path, cw, ch, canvas, 2)


def main():
    a = sys.argv[1:]
    opt = lambda k, d: a[a.index(k) + 1] if k in a else d   # noqa: E731
    src = opt("--src", str(ROOT / "work/dw1/disks/us") if (ROOT / "work/dw1/disks/us/ETCDAT/TAMA.TMD").exists()
              else str(ROOT / "Digimon World (USA).bin"))
    out = Path(opt("--out", str(ROOT / "work/out/mods/g8")))
    tmd, tim_bytes = read_sources(src)
    objs = parse_tmd(tmd)
    if len(objs) != EGGS * PARTS:
        raise SystemExit(f"TAMA.TMD has {len(objs)} objects, expected {EGGS * PARTS}")
    new_tmd, used = build_tmd(objs, len(tmd))
    # self-check: objects 0-23 read back exactly as the original's, 24-29 (egg 5) as the pattern egg's with CLUT row
    # MODEL_ROW, and 30-35 (egg 6) as egg 5's, through the very same prims
    new, table = parse_tmd(new_tmd), tmd_table(new_tmd)
    assert len(new) == ALL_EGGS * PARTS and new[:EGGS * PARTS] == objs, "the original eggs changed"
    for k in range(PARTS):
        o, p = new[24 + k], objs[PATTERN_SLOT * PARTS + k]
        assert o[:2] == p[:2] and o[3] == p[3] and o[2] == recolour_prims(p[2], clut_id(MODEL_ROW)), f"egg 5 part {k}"
        assert new[30 + k] == o and table[30 + k] == table[24 + k], f"egg 6 part {k} does not share egg 5's"
    assert len({t[4] for t in table}) == (ALL_EGGS - len(SHARED_PRIMS)) * PARTS
    tim, end = Tim.parse(tim_bytes)
    new_tim = build_tim(tim).build() + tim_bytes[end:]
    assert len(new_tim) == len(tim_bytes)
    old_words = struct.unpack("<256H", tim.clut)
    new_words = struct.unpack("<256H", Tim.parse(new_tim)[0].clut)
    changed = {CLUT_Y + i // 16 for i in range(256) if old_words[i] != new_words[i]}
    assert changed == {MODEL_ROW, ICON_ROW, EGG6_ROW}, f"CLUT rows changed: {sorted(changed)}"
    assert Tim.parse(new_tim)[0].image == tim.image
    out.mkdir(parents=True, exist_ok=True)
    (out / "TAMA.TMD").write_bytes(new_tmd)
    (out / "TAMA.TIM").write_bytes(new_tim)
    png = Path(opt("--preview", str(ROOT / "work/out/previews/g10_eggs.png")))
    preview(Tim.parse(new_tim)[0], new_tmd, png)
    pal = struct.unpack_from("<16H", Tim.parse(new_tim)[0].clut, (MODEL_ROW - CLUT_Y) * 32)
    pal6 = struct.unpack_from("<16H", Tim.parse(new_tim)[0].clut, (EGG6_ROW - CLUT_Y) * 32)
    print(f"TAMA.TMD: {len(new)} objects (6 eggs, shared geometry; egg 6 shares egg 5's prims) in {used} of "
          f"{len(new_tmd)} B; egg 5 = egg {PATTERN_SLOT + 1}'s UVs with CLUT row {MODEL_ROW}; TAMA.TIM rows "
          f"{MODEL_ROW}/{ICON_ROW} = egg {COLOUR_SLOT + 1}'s ramp at hue {HUE} ({' '.join(f'{pal[i]:04x}' for i in RAMP)}), "
          f"row {EGG6_ROW} = egg 6 (shell {pal6[SHELL]:04x}, ramp {' '.join(f'{pal6[i]:04x}' for i in RAMP)}); "
          f"-> {out}, preview {png}")


if __name__ == "__main__":
    main()
