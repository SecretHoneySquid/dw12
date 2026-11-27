# Closed eyes in an added species' sleep (slot 0x09), the way retail DW1 changes a face: eye frames stored with the
# species and copied over its face in VRAM (retail: MoveImage ops in every animation, anim.c tickAnimation case
# 0x3000). The copies are made by game code (g15_sleep_eyes_patch_sources.py, from the "sleep_eyes" this writes
# into the build JSON): startAnimation copies the open eyes back for every slot, tickAnimation closes them on the
# sleep's ticks (sleep_ticks). The animations themselves are not touched.
#   python species_eyes.py apply <species build dir> <species.json> <dw2 extracted dir> [STEM ...]
#   python species_eyes.py plan  <species build dir> <species.json> <dw2 extracted dir> [STEM ...]   (prints only)
#   python species_eyes.py check <species build dir> <species.json> <dw2 extracted dir> [STEM ...]   (frames intact?)
# species.json "sleep_eyes" per species:
#   {"from": "dw2"}: DW2's own blink frames (the model's GfxTexAnimPart rows, games/dw2/src/main/anim.c
#     Gfx_AnimateModelTex: per eye the face rect and its open / half-closed / closed frames; DW2 closes the eyes in
#     its sleep and knock-down), read from the DW2 texture, so frames the V-pet sprites or the 128-row cut lost
#     come back.
#   {"eyes": [{"rect": [X, Y, W, H], "eye": [CX, CY, RX, RY], ...}, ...]}: frames derived from the open eye (no DW2
#     model): the face rect (texture pixels, X and W multiples of 4: a copy moves 16-bit units) and the eye's ellipse
#     in it; the closed frame fills the ellipse with the skin around it (in each texel's own palette row) and draws
#     the lid line, the half frame lowers the upper lid. Per eye: "line" (where the closed lid line meets the
#     corners, a share of RY below the centre, default 0.2), "dip" (how far its middle sags, share of RY, 0.3),
#     "thick" (px, 1; 0: no line), "half" / "half_dip" / "half_thick" (the half lid's edge), "shade" (the fold
#     over the line, 0.25), "turn" (degrees: the lid's down in the texture; default found from the model), "dark"
#     ("rrggbb": the line colour, default the eye's darkest), "skin" ([r, g, b]: a plain fill instead of the skin
#     around), "fill_all" (every sampled texel in the ellipse, not only the eye's palette row's), "palette"
#     ({"INDEX": "rrggbb"}: entries of the eye's palette row set to these colours first, the texels only that row
#     samples moved to the nearest remaining entry: a lid colour the row lacks), "drowsy": false (no half frame).
#   Both: "close" (the sleep's tick where the eyes shut; default the middle), "flutter" (default true: half open 5
#   ticks later, shut again 4 after, as Agumon's sleep, when the slot is long enough), "store": "texture" (default)
#   or "mmd" (an eye too big for the free texels: the frames go after the model file's last animation, where the
#   game loads them with LoadImage).
# Texture frames go where DW2 had them when that place is inside the texture (and outside the flat sprite's corner,
# 224-255 x 96-127, unless primitives sample that corner, so the V-pet sprite cannot be there); else into free
# texels (no primitive samples them: vpet_sprites.used_map); an eye that finds no room whole is cut into pieces, and
# pieces with the same texels share one copy. The build JSON gets "sleep_eyes": the pieces (face rect, frame
# places or model-file offsets), the reserved rects (frames and face rects: vpet_sprites.py places the V-pet sprites
# around them) and a crc of the stored frames (the patch script refuses frames a later rebuild overwrote).
# Idempotent: run it again after anything rebuilds the texture or model, then vpet_sprites.py apply
# (build_species_batch.py does both).
import json
import math
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_mmd as M  # noqa: E402
import tim as T  # noqa: E402

SLEEP = 0x09
CORNER = (224, 96, 32, 32)            # the retail flat sprite's corner (model.c renderFlatDigimon)
DEFAULT_MAX_MMD = 0x18800             # dw1_new_species.MAX_MMD: the PS1 partner buffer


# ---------------------------------------------------------------- texture helpers


def indices(tim):
    return bytearray(tim.indices())


def pack(tim, idx):
    tim.image = bytes(idx[i] | (idx[i + 1] << 4) for i in range(0, len(idx), 2))


def get_rect(idx, width, x, y, w, h):
    return [list(idx[(y + j) * width + x:(y + j) * width + x + w]) for j in range(h)]


def put_rect(idx, width, x, y, block):
    for j, line in enumerate(block):
        idx[(y + j) * width + x:(y + j) * width + x + len(line)] = bytes(line)


def overlaps(a, b):
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def texel_rows(mmd):
    """Per texel (256 x 128) the CLUT rows of the primitives whose triangles cover its centre."""
    rows = [set() for _ in range(256 * 128)]
    for ob in mmd.tmd.objects:
        for p in M.decode_prims(ob["prims"]):
            row = ((p["cba"] >> 6) & 0x1FF) - 488
            uv = [(u, v % 128) for u, v in p["uvs"]]
            for (x0, y0), (x1, y1), (x2, y2) in [uv[:3]] + ([[uv[1], uv[3], uv[2]]] if len(uv) == 4 else []):
                area = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
                if not area:
                    continue
                for y in range(max(0, min(y0, y1, y2)), min(127, max(y0, y1, y2)) + 1):
                    for x in range(max(0, min(x0, x1, x2)), min(255, max(x0, x1, x2)) + 1):
                        fx, fy = x + 0.5, y + 0.5
                        w0 = ((x1 - fx) * (y2 - fy) - (x2 - fx) * (y1 - fy)) / area
                        w1 = ((x2 - fx) * (y0 - fy) - (x0 - fx) * (y2 - fy)) / area
                        if min(w0, w1, 1 - w0 - w1) >= -1e-6:
                            rows[y * 256 + x].add(row)
    return rows


# ---------------------------------------------------------------- DW2 frames


def dw2_parts(model):
    """The model's eye parts (Gfx_AnimateModelTex's first two GfxTexAnimPart rows): (dst x, y, w, h in 16-bit units
    and rows of the DW2 texture, then the open, half-closed and closed frames' x, y)."""
    out = []
    for k in range(2):
        r = model.raw[model.texanim_off + 10 * k:model.texanim_off + 10 * k + 10]
        if r[0] != 0xFF:
            out.append(list(r))
    return out


def to_dw1(x, y, w, h):
    """A DW2 texture rect (16-bit units, rows) in the DW1 slot (dw1_skin_from_dw2.build_texture: DW2 rows 0-127 on
    the left half, rows 112-239 on the right half), or None when the converted texture lacks it."""
    if y + h <= 128:
        return (x, y)
    if y >= 112 and y + h <= 240:
        return (x + 32, y - 112)
    return None


def dw2_eyes(sp, dw2_dir, idx1):
    import dw2_model as D
    did = int(sp["dw2"], 0)
    row = next(r for r in D.load_index(dw2_dir) if r[0] == did)
    model = D.Model((Path(dw2_dir) / f"{row[2]:03X}.bin").read_bytes())
    src = model.tim.indices()
    sw = model.tim.width_px
    eyes = []
    for part in dw2_parts(model):
        dx, dy, w, h = part[:4]
        dst = to_dw1(dx, dy, w, h)
        if dst is None:
            raise SystemExit(f"{sp['stem']}: DW2 eye rect {part[:4]} is not in the DW1 texture")
        dst_px = (dst[0] * 4, dst[1], w * 4, h)
        frames = {}
        for name, k in (("open", 4), ("half", 6), ("closed", 8)):
            fx, fy = part[k], part[k + 1]
            block = []
            for j in range(h):
                line = []
                for i in range(w * 4):
                    x = fx * 4 + i
                    if x < sw and fy + j < model.tim.height:
                        line.append(src[(fy + j) * sw + x])
                    else:   # past DW2's 128-pixel width (Mushroomon's closed frame): the face's own texel
                        line.append(idx1[(dst_px[1] + j) * 256 + dst_px[0] + i])
                block.append(line)
            frames[name] = {"block": block, "dw2": (fx, fy)}
        e = shrink({"dst": dst_px, "frames": frames}, get_rect(idx1, 256, *dst_px))
        w4, h = e["dst"][2] // 4, e["dst"][3]
        for f in e["frames"].values():   # DW2's own place, as the converted texture has it
            nat = to_dw1(f["dw2"][0] + f["off"][0] // 4, f["dw2"][1] + f["off"][1], w4, h)
            f["natural"] = None if nat is None or nat[0] + w4 > 64 else (nat[0] * 4, nat[1])
        eyes.append(e)
    return eyes


def shrink(e, baked):
    """The eye cut down to the texels that differ between the face as the texture has it and any frame (whole 16-bit
    units across): a copy restores or closes just those, so the frames take less room."""
    x, y, w, h = e["dst"]
    blocks = [baked] + [f["block"] for f in e["frames"].values()]
    diff = [(i, j) for j in range(h) for i in range(w) if len({b[j][i] for b in blocks}) > 1]
    if not diff:
        raise SystemExit(f"eye {e['dst']}: its frames are all alike")
    x0, x1 = min(i for i, _ in diff) // 4 * 4, (max(i for i, _ in diff) // 4 + 1) * 4
    y0, y1 = min(j for _, j in diff), max(j for _, j in diff) + 1
    for f in e["frames"].values():
        f["block"] = [line[x0:x1] for line in f["block"][y0:y1]]
        f["off"] = (x0, y0)
    e["dst"] = (x + x0, y + y0, x1 - x0, y1 - y0)
    return e


# ---------------------------------------------------------------- derived frames


def eye_row(rows, rect, ell):
    count = {}
    x, y, w, h = rect
    cx, cy, rx, ry = ell
    for j in range(y, y + h):
        for i in range(x, x + w):
            if ((i + 0.5 - cx) / rx) ** 2 + ((j + 0.5 - cy) / ry) ** 2 <= 1:
                for r in rows[j * 256 + i]:
                    count[r] = count.get(r, 0) + 1
    if not count:
        raise SystemExit(f"no primitive samples the eye at {ell}")
    return max(count, key=count.get)


def nearest(pal, c, allowed=None):
    best, bi = None, 0
    for i, p in enumerate(pal):
        if allowed is not None and i not in allowed:
            continue
        d = sum((a - b) ** 2 for a, b in zip(p[:3], c))
        if best is None or d < best:
            best, bi = d, i
    return bi


def set_palette(tim, idx, rows, row, spec):
    """species.json "palette": entries of `row` set to new colours; the texels only that row samples which used
    those entries move to the nearest remaining entry first (texels other rows sample too are left alone)."""
    pal = tim.palette(row)
    new = {int(k): tuple(int(v[i:i + 2], 16) for i in (0, 2, 4)) for k, v in spec.items()}
    keep = [i for i in range(16) if i not in new]
    moved = 0
    for t in range(256 * 128):
        if rows[t] == {row} and idx[t] in new:
            idx[t] = nearest(pal, pal[idx[t]][:3], keep)
            moved += 1
    clut = bytearray(tim.clut)
    for i, (r, g, b) in new.items():
        struct.pack_into("<H", clut, (row * 16 + i) * 2, (r >> 3) | ((g >> 3) << 5) | ((b >> 3) << 10))
    tim.clut = bytes(clut)
    return moved


def texture_down(mmd, meta, rect):
    """Where the model's down (DW1 +y; the idle's first frame) runs in the texture over the triangles whose centre
    samples `rect`: each triangle's world down, in its plane, mapped through its UVs; a unit (du, dv)."""
    skel = [tuple(b) for b in meta["skeleton"]]
    w = M.world_matrices(skel, M.bind_pose(mmd.anim.anims[mmd.anim.table[0]], meta["bone_count"]))
    obj_bone = {o: b for b, (o, _) in enumerate(skel) if o >= 0}
    x, y, rw, rh = rect
    acc = [0.0, 0.0]
    for oi, ob in enumerate(mmd.tmd.objects):
        r, t = w[obj_bone[oi]]
        vs = [struct.unpack_from("<3h", mmd.tmd.vpool, (ob["v_index"] + k) * 8) for k in range(ob["nv"])]
        world = [[sum(r[i][k] * v[k] for k in range(3)) + t[i] for i in range(3)] for v in vs]
        for p in M.decode_prims(ob["prims"]):
            uv = [(u, v % 128) for u, v in p["uvs"]]
            ids = p["verts"]
            for tri in [(0, 1, 2)] + ([(1, 3, 2)] if len(ids) == 4 else []):
                (u0, v0), (u1, v1), (u2, v2) = (uv[k] for k in tri)
                if not (x <= (u0 + u1 + u2) / 3 < x + rw and y <= (v0 + v1 + v2) / 3 < y + rh):
                    continue
                p0, p1, p2 = (world[ids[k]] for k in tri)
                e1 = [p1[i] - p0[i] for i in range(3)]
                e2 = [p2[i] - p0[i] for i in range(3)]
                g11 = sum(c * c for c in e1)
                g12 = sum(a * b for a, b in zip(e1, e2))
                g22 = sum(c * c for c in e2)
                det = g11 * g22 - g12 * g12
                if det <= 1e-6:
                    continue
                # world down (0, 1, 0) as a e1 + b e2 (least squares in the plane), then its UV change
                b1, b2 = e1[1], e2[1]
                ca, cb = (g22 * b1 - g12 * b2) / det, (g11 * b2 - g12 * b1) / det
                d_u, d_v = ca * (u1 - u0) + cb * (u2 - u0), ca * (v1 - v0) + cb * (v2 - v0)
                n = math.hypot(d_u, d_v)
                if n > 1e-9:
                    wt = math.sqrt(det)   # the triangle's area (x2)
                    acc[0] += wt * d_u / n
                    acc[1] += wt * d_v / n
    n = math.hypot(*acc)
    return (acc[0] / n, acc[1] / n) if n > 1e-9 else (0.0, 1.0)


def derived_eye(stem, e, tim, idx, rows, down=(0.0, 1.0)):
    x, y, w, h = e["rect"]
    if x % 4 or w % 4:
        raise SystemExit(f"{stem}: eye rect {e['rect']}: X and W must be multiples of 4")
    cx, cy, rx, ry = e["eye"]
    row = eye_row(rows, e["rect"], e["eye"])
    pals = {r: [p[:3] for p in tim.palette(r)] for r in range(16)}
    pal = pals[row]
    opened = get_rect(idx, 256, x, y, w, h)

    def pal_at(i, j):   # the palette a texel shows with: the eye's row, else the row of the primitives that sample it
        rs = rows[j * 256 + i]
        return pal if row in rs or not rs else pals[min(rs)]

    def inside(i, j, grow=0.0):
        return ((i + 0.5 - cx) / (rx + grow)) ** 2 + ((j + 0.5 - cy) / (ry + grow)) ** 2 <= 1

    def masked(i, j):   # the texels a closed lid covers
        if e.get("fill_all"):   # the eye's own island: every sampled texel in the ellipse grown by a texel
            return bool(rows[j * 256 + i]) and inside(i, j, 1.0)
        return inside(i, j, 0.6)

    # skin: texels of the rect outside the eye (and a texel's margin) that this row samples; "skin" when given
    ring = [(i, j, pal[opened[j - y][i - x]]) for j in range(y, y + h) for i in range(x, x + w)
            if not inside(i, j, 1.0) and row in rows[j * 256 + i]]
    skin = e.get("skin")
    if skin is None and len(ring) < 6:
        raise SystemExit(f"{stem}: too little skin around the eye at {e['rect']}: give \"skin\"")

    def fill(i, j):
        if skin is not None:
            return tuple(skin)
        acc, wsum = [0.0, 0.0, 0.0], 0.0
        for a, b, c in ring:
            wt = 1.0 / ((a - i) ** 2 + (b - j) ** 2 + 0.25)
            wsum += wt
            for k in range(3):
                acc[k] += wt * c[k]
        return tuple(v / wsum for v in acc)

    used = {opened[j - y][i - x] for j in range(y, y + h) for i in range(x, x + w) if inside(i, j)}
    dark = min(used, key=lambda k: sum(pal[k]))   # the eye's outline colour: its darkest
    if e.get("dark"):
        dark = nearest(pal, tuple(int(e["dark"][k:k + 2], 16) for k in (0, 2, 4)))

    # the lid's own axes: "down" is where the model's down (its idle pose) runs in the texture (texture_down), so a
    # turned or mirrored eye island still gets a lid line across the eye and a half lid from above
    du, dv = down
    au, av = dv, -du                                   # across

    def radius(u, v):
        return 1.0 / math.sqrt((u / rx) ** 2 + (v / ry) ** 2)
    ra, rb = radius(au, av), radius(du, dv)

    def frame_coords(i, j):
        pu, pv = i + 0.5 - cx, j + 0.5 - cy
        return pu * au + pv * av, pu * du + pv * dv

    def frame(kind):
        """closed: the lid fills the eye, a line where the lids meet (a share `line` of the eye's half height below
        its middle at the corners, its middle `dip` lower); half: the upper lid down to its edge (`half` above the
        middle at the corners, its middle `half_dip` higher), the eye under it as it is."""
        block = [line[:] for line in opened]
        thick = e.get("thick", 1) if kind == "closed" else e.get("half_thick", e.get("thick", 1))
        if kind == "closed":
            def curve(a):
                return (e.get("line", 0.2) + e.get("dip", 0.3) * (1 - min(1.0, (a / ra) ** 2))) * rb
        else:
            def curve(a):
                return -(e.get("half", 0.1) + e.get("half_dip", 0.15) * (1 - min(1.0, (a / ra) ** 2))) * rb
        shade = e.get("shade", 0.25)
        for j in range(y, y + h):
            for i in range(x, x + w):
                if not masked(i, j):
                    continue
                a, b = frame_coords(i, j)
                off = b - curve(a)
                on_line = abs(off) <= thick / 2 and abs(a) <= ra * 1.02
                if kind == "half" and off > thick / 2:   # under the half lid's edge: the eye as it is
                    continue
                if on_line:
                    block[j - y][i - x] = nearest(pal_at(i, j), pal[dark])
                    continue
                c = fill(i, j)
                if shade and -thick / 2 - 1.0 <= off < -thick / 2 and abs(a) <= ra:   # the lid's fold over the line
                    c = tuple(v * (1 - shade) + q * shade for v, q in zip(c, pal[dark]))
                block[j - y][i - x] = nearest(pal_at(i, j), c)
        return block

    frames = {"open": {"block": opened}, "closed": {"block": frame("closed")}}
    if e.get("drowsy", True):
        frames["half"] = {"block": frame("half")}
    e = shrink({"dst": (x, y, w, h), "row": row, "frames": frames}, opened)
    for f in e["frames"].values():
        f["natural"] = None
    return e


# ---------------------------------------------------------------- placing


GRIDS = [(1, 1), (1, 2), (1, 3), (1, 4), (2, 2), (2, 3), (2, 4), (4, 4), (4, 6), (8, 6), (8, 8)]   # (columns, rows)


def place(stem, eyes, used, avoid, baked_of):
    """Frame places: DW2's own when it is free, else the first free spot (16-bit aligned, row by row). `used`:
    texels primitives sample; `avoid`: rects tried last (where the V-pet sprites would go). An eye whose frames find no
    room whole is cut into a grid of pieces (GRIDS: bands of rows first), each piece a copy of its own; a piece no
    frame changes is left out and pieces with the same texels share one stored copy (a closed lid's plain skin).
    Returns the pieces (each with its own face rect and frame places) and the reserved rects."""
    taken = []
    cx, cy, cw, ch = CORNER   # primitives sample the flat sprite's corner: the V-pet sprite cannot go there (vpet_sprites
    corner_art = any(used[(cy + j) * 256 + cx + i] for j in range(ch) for i in range(cw))   # flat_places), frames may

    def free(r, soft=True, sampled=True):
        x, y, w, h = r
        if x < 0 or y < 0 or x + w > 256 or y + h > 128 or (overlaps(r, CORNER) and not corner_art):
            return False
        if any(overlaps(r, t) for t in taken) or (soft and any(overlaps(r, a) for a in avoid)):
            return False
        return not sampled or not any(used[(y + j) * 256 + x + i] for j in range(h) for i in range(w))

    faces = [tuple(e["dst"]) for e in eyes]   # the game rewrites these: no frame may lie in one
    taken += faces
    pieces = []
    for e in eyes:
        x, y, w, h = e["dst"]
        baked = baked_of(e["dst"])
        for nc, nr in GRIDS:
            if w // 4 < nc or h < nr:
                continue
            xs = [x0 // 4 * 4 for x0 in (w * k // nc for k in range(nc))] + [w]
            ys = [h * k // nr for k in range(nr + 1)]
            mark, got, store, ok = len(taken), [], {}, True
            for y0, y1 in zip(ys, ys[1:]):
                for x0, x1 in zip(xs, xs[1:]):
                    if x1 <= x0:
                        continue
                    names = list(e["frames"])
                    blocks = {n: [line[x0:x1] for line in e["frames"][n]["block"][y0:y1]] for n in names}
                    if all(blocks[n] == [line[x0:x1] for line in baked[y0:y1]] for n in names):
                        continue   # nothing changes here
                    piece = {"dst": (x + x0, y + y0, x1 - x0, y1 - y0), "frames": {}}
                    for name in names:
                        key = repr(blocks[name])
                        if key not in store:
                            f = e["frames"][name]
                            pw, ph = x1 - x0, y1 - y0
                            nat = (f["natural"][0] + x0, f["natural"][1] + y0) if f["natural"] else None
                            spot = None
                            for soft in (True, False):   # first clear of the V-pet sprites' spots, so they can stay
                                if nat and free(nat + (pw, ph), soft, sampled=False):
                                    spot = nat   # the texels there are the frame's own in the converted texture
                                else:
                                    spot = next(((sx, sy) for sy in range(0, 129 - ph) for sx in range(0, 257 - pw, 4)
                                                 if free((sx, sy, pw, ph), soft)), None)
                                if spot:
                                    break
                            if spot is None:
                                ok = False
                                break
                            store[key] = spot
                            taken.append(spot + (pw, ph))
                        piece["frames"][name] = {"block": blocks[name], "at": store[key]}
                    if not ok:
                        break
                    got.append(piece)
                if not ok:
                    break
            if ok:
                pieces += got
                break
            del taken[mark:]
        else:
            raise SystemExit(f"{stem}: no free texels for the {w} x {h} eye frames at {e['dst']}, even in pieces")
    return pieces, taken[len(faces):]


# ---------------------------------------------------------------- frames in the model file (giant eyes)

MAGIC = b"DW12EYES"


def strip_mmd_frames(data):
    """The MMD without frames a run before appended (MAGIC's block at the end of an animation's bytes: the file's
    last one, or wherever a splice since then put that animation)."""
    mmd = M.Mmd.parse(data)
    hit = False
    for i, b in enumerate(mmd.anim.anims):
        pos = b.rfind(MAGIC)
        if pos >= 0 and pos + 16 <= len(b):
            pad, _, n = struct.unpack_from("<HHI", b, pos + 8)
            if pos + 16 + n == len(b):
                mmd.anim.anims[i] = b[:pos - pad]
                hit = True
    return mmd.build() if hit else data


def pack_rows(block):
    return b"".join(bytes(line[i] | (line[i + 1] << 4) for i in range(0, len(line), 2)) for line in block)


def append_mmd_frames(data, eyes):
    """Each eye's frames as LoadImage data (4-bit rows, 4-byte aligned) after the last animation's stream end, where
    the animation code never reads: MAGIC, its padding and length, then the frames. Returns the new MMD and per eye
    per frame the byte offset in the block after its 16-byte head (frames_block: where the block is in a file)."""
    pad = -len(data) % 4
    body, offs = bytearray(), []
    for e in eyes:
        o = {}
        for name, f in e["frames"].items():
            o[name] = len(body)
            body += pack_rows(f["block"])
            body += bytes(-len(body) % 4)
        offs.append(o)
    return data + bytes(pad) + MAGIC + struct.pack("<HHI", pad, 0, len(body)) + bytes(body), offs


def frames_block(data):
    """(offset of the frames after the block's head from the file's animation table (the game's entity->animPtr),
    the block's bytes) in an MMD as it is: g3_build.py drops template texture copies from the animations before the
    disc (dw1_mmd.strip_texmove_mmd), which moves the block, so g15 finds it in that file. None when it has none."""
    pos = data.rfind(MAGIC)
    if pos < 0 or pos + 16 > len(data):
        return None
    pad, _, n = struct.unpack_from("<HHI", data, pos + 8)
    if pos + 16 + n > len(data):
        return None
    anim_at = struct.unpack_from("<I", data, 4)[0]
    return pos + 16 - anim_at, data[pos:pos + 16 + n]


# ---------------------------------------------------------------- the build JSON's record, its check


def sleep_ticks(fc, close=None, flutter=True, half=True):
    """The sleep ticks the game copies on (g15_sleep_eyes_patch_sources.py, anim.c dw12SleepEyesTick, same rule):
    half closed on tick 1, closed on `close` (default the middle: (frame count + 1) / 2), then half closed 5 ticks
    later and closed 4 after that when that ends 6 ticks before the slot."""
    c = close or (fc + 1) // 2
    out = ([(1, "half")] if half else []) + [(c, "closed")]
    if half and flutter and c + 9 <= fc - 6:
        out += [(c + 5, "half"), (c + 9, "closed")]
    return out


# ---------------------------------------------------------------- the faint (slot 0x2B), 2026-11-19

FAINT = 0x2B


def covers(tri, rect):
    """Whether the texture triangle samples a texel (its centre) of the rect (x, y, w, h)."""
    (x0, y0), (x1, y1), (x2, y2) = tri
    x, y, w, h = rect
    area = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
    if not area:
        return False
    for j in range(max(y, min(y0, y1, y2)), min(y + h, max(y0, y1, y2) + 1)):
        for i in range(max(x, min(x0, x1, x2)), min(x + w, max(x0, x1, x2) + 1)):
            fx, fy = i + 0.5, j + 0.5
            w0 = ((x1 - fx) * (y2 - fy) - (x2 - fx) * (y1 - fy)) / area
            w1 = ((x2 - fx) * (y0 - fy) - (x0 - fx) * (y2 - fy)) / area
            if min(w0, w1, 1 - w0 - w1) >= -1e-6:
                return True
    return False


def face_vertices(mmd, skel, pieces):
    """Per bone: the model vertices (in the bone's own frame) of the primitives that sample a face rect, or {}.
    Standard library only: g3_build runs g15 with an isolated Python."""
    obj_bone = {o: b for b, (o, _) in enumerate(skel) if o >= 0}
    out = {}
    for oi, ob in enumerate(mmd.tmd.objects):
        if oi not in obj_bone or not ob["nv"]:
            continue
        vs = [struct.unpack_from("<3h", mmd.tmd.vpool, (ob["v_index"] + j) * 8) for j in range(ob["nv"])]
        for p in M.decode_prims(ob["prims"]):
            uv = [(u, v % 128) for u, v in p["uvs"]]
            tris = [uv[:3]] + ([[uv[1], uv[3], uv[2]]] if len(uv) == 4 else [])
            if any(covers(t, pc["dst"]) for pc in pieces for t in tris):
                out.setdefault(obj_bone[oi], set()).update(vs[i] for i in p["verts"])
    return {b: sorted(s) for b, s in out.items()}


def faint_ticks(mmd, meta, pieces, half=True):
    """The faint's ticks the game copies on (g15_sleep_eyes_patch_sources.py, anim.c dw12SleepEyesTick, same rule),
    as animation frames (1 = the first, the frame counter tickAnimation compares): timed from the slot itself, so a
    replaced faint keeps its eyes right. The face (the centroid of the vertices whose primitives sample a face rect)
    is followed over slot 0x2B (root track included): from its highest point (the stance, or the top of the hop most
    DW2 knock-downs have) to where it rests at the end, the eyes go half closed a quarter of the way down and shut
    where it lands: within a tenth of that drop of its rest, or within three tenths where the fall stops (the next
    tick drops less than 3 % of it; a slump that settles slowly, a bounce). A face that hardly moves (under 10 units): half on frame
    1, shut in the middle. DW2 closes the eyes for its whole knock-down (Gfx_AnimAllowsBlink: anim 0x16)."""
    import dw1_anim as A
    skel = [tuple(x) for x in meta["skeleton"]]
    if FAINT >= len(mmd.anim.table) or mmd.anim.table[FAINT] is None:
        return []
    blob = mmd.anim.anims[mmd.anim.table[FAINT]]
    fc = int.from_bytes(blob[:2], "little") & 0x7FFF
    pts = face_vertices(mmd, skel, pieces)
    sim, tl = A.play(blob, meta["bone_count"], ticks=fc + 1, keep_root=True, return_timeline=True)
    hs = []
    for fr in sim:
        pose = [((0, 0, 0), (0, 0, 0), (4096, 4096, 4096))] + \
               [(tuple(v[3:6]), tuple(v[6:9]), tuple(v[0:3])) for v in fr[1:]]
        mats = M.world_matrices(skel, pose)
        ys = [sum(mats[b][0][1][q] * v[q] for q in range(3)) + mats[b][1][1] for b, vs in pts.items() for v in vs]
        hs.append(-(sum(ys) / len(ys) + fr[0][7]) if ys else 0.0)   # y down
    if not pts or max(hs) - hs[-1] < 10:
        return ([(1, "half")] if half else []) + [((fc + 1) // 2, "closed")]
    top = hs.index(max(hs))
    span = hs[top] - hs[-1]
    hs.append(hs[-1])
    shut = next(t for t in range(top, len(hs)) if hs[t] <= hs[-1] + 0.1 * span or
                (hs[t] <= hs[-1] + 0.3 * span and hs[t + 1] - hs[t] > -0.03 * span))
    down = next(t for t in range(top, len(hs)) if hs[t] <= hs[top] - 0.25 * span)
    out = [(tl[down], "half")] if half and down < shut else []
    return out + [(tl[shut], "closed")]


def stored_bytes(d, stem, info):
    """The bytes the record says hold the frames: the texture's frame rects (in order) or the model file's block."""
    if info["store"] == "mmd":
        got = frames_block((d / f"{stem}.MMD").read_bytes())
        return got[1] if got else b""
    tim, _ = T.Tim.parse((d / f"{stem}.TIM").read_bytes(), 0)
    idx = indices(tim)
    out = bytearray()
    for p in info["pieces"]:
        w, h = p["dst"][2], p["dst"][3]
        for n in ("open", "half", "closed"):
            if n in p:
                for line in get_rect(idx, 256, p[n][0], p[n][1], w, h):
                    out += bytes(line)
    return bytes(out)


def check(d, stem):
    """None when the build JSON's sleep_eyes matches the texture / model file, else what is wrong."""
    import zlib
    meta = json.loads((d / f"{stem}.json").read_text(encoding="utf-8"))
    info = meta.get("sleep_eyes")
    if not info:
        return "no sleep_eyes in the build JSON"
    try:
        got = f"{zlib.crc32(stored_bytes(d, stem, info)):08x}"
    except (ValueError, struct.error) as e:
        return f"cannot read the stored frames ({e})"
    return None if got == info.get("check") else f"stored frames changed (crc {got}, recorded {info.get('check')})"


# ---------------------------------------------------------------- main


def process(d, sp, dw2_dir, write):
    import zlib
    stem = sp["stem"]
    opts = sp["sleep_eyes"]
    meta_p = d / f"{stem}.json"
    meta = json.loads(meta_p.read_text(encoding="utf-8"))
    data = strip_mmd_frames((d / f"{stem}.MMD").read_bytes())
    mmd = M.Mmd.parse(data)
    raw = (d / f"{stem}.TIM").read_bytes()
    tim, _ = T.Tim.parse(raw, 0)
    if tim.width_px != 256 or tim.height != 128 or tim.pmode != 0:
        raise SystemExit(f"{stem}: not a 256 x 128 4-bit texture")
    idx = indices(tim)
    rows = texel_rows(mmd)
    moved = 0
    if opts.get("from") == "dw2":
        eyes = dw2_eyes(sp, dw2_dir, idx)
    else:
        eyes = []
        for e in opts["eyes"]:
            if e.get("palette"):
                moved += set_palette(tim, idx, rows, eye_row(rows, e["rect"], e["eye"]), e["palette"])
            if e.get("turn") is None:
                down = texture_down(mmd, meta, e["rect"])
            else:   # "turn": degrees from the texture's own down (v)
                down = (math.sin(math.radians(e["turn"])), math.cos(math.radians(e["turn"])))
            eyes.append(derived_eye(stem, e, tim, idx, rows, down))
    store = opts.get("store", "texture")
    reserved = []
    if store == "texture":
        import vpet_sprites as V
        used, _ = V.used_map(mmd)
        # where the V-pet sprites go on this model without any frames (vpet_sprites.flat_places, the same greedy
        # choice): frames keep clear of those when they can, so the sprites stay put and the result does not depend
        # on an earlier run
        avoid = [(u, v, 15, 15) for u, v in V.flat_places(used)]
        eyes, reserved = place(stem, eyes, used, avoid, lambda r: get_rect(idx, 256, *r))
        for e in eyes:
            for f in e["frames"].values():
                put_rect(idx, 256, f["at"][0], f["at"][1], f["block"])
        pieces = [{"dst": list(e["dst"]), **{n: list(f["at"]) for n, f in e["frames"].items()}} for e in eyes]
        new = data
    elif store == "mmd":
        new, offs = append_mmd_frames(data, eyes)
        pieces = [{"dst": list(e["dst"]), **o} for e, o in zip(eyes, offs)]
    else:
        raise SystemExit(f"{stem}: sleep_eyes store {store!r}: texture or mmd")
    if any(p["dst"][0] % 4 or p["dst"][2] % 4 for p in pieces):
        raise SystemExit(f"{stem}: a face rect is not whole 16-bit units across")
    pack(tim, idx)
    budget = int(sp.get("max_mmd", DEFAULT_MAX_MMD))
    if len(new) > budget:
        raise SystemExit(f"{stem}: MMD {len(new)} B > {budget}")
    if M.Mmd.parse(new).build() != new:
        raise SystemExit(f"{stem}: MMD does not parse back")
    idx_sleep = mmd.anim.table[SLEEP] if SLEEP < len(mmd.anim.table) else None
    if idx_sleep is None:
        raise SystemExit(f"{stem}: no sleep animation (slot 0x09)")
    fc = int.from_bytes(mmd.anim.anims[idx_sleep][:2], "little") & 0x7FFF
    ticks = sleep_ticks(fc, opts.get("close"), opts.get("flutter", True), all("half" in p for p in pieces))
    # reserved for the V-pet sprites (vpet_sprites.apply): the stored frames and the face rects (the game copies over
    # the whole face rect, unsampled texels in it too)
    reserved = list(reserved) + [tuple(p["dst"]) for p in pieces if tuple(p["dst"]) not in reserved]
    info = {"source": "dw2" if opts.get("from") == "dw2" else "derived", "store": store, "pieces": pieces,
            "reserved": [list(r) for r in reserved], "close": opts.get("close"), "flutter": opts.get("flutter", True)}
    line = (f"{stem}: {len(pieces)} piece(s) {[p['dst'] for p in pieces]} in the {store}, frames "
            f"{[[p[n] for n in ('open', 'half', 'closed') if n in p] for p in pieces]}; sleep {fc} ticks, copies on "
            f"{ticks}; MMD {len(new)} B (of {budget})" + (f"; {moved} texels re-paletted" if moved else ""))
    if write:
        tim_bytes = tim.build()
        (d / f"{stem}.TIM").write_bytes(tim_bytes + raw[len(tim_bytes):])
        (d / f"{stem}.MMD").write_bytes(new)
        meta["mmd_size"] = len(new)
        meta["sleep_eyes"] = info
        info["check"] = f"{zlib.crc32(stored_bytes(d, stem, info)):08x}"
        meta_p.write_text(json.dumps(meta, indent=1), encoding="utf-8")
    return line


def main():
    a = sys.argv[1:]
    if len(a) < 4 or a[0] not in ("apply", "plan", "check"):
        sys.exit("usage: species_eyes.py apply|plan|check <species build dir> <species.json> <dw2 extracted dir> [STEM ...]")
    root, cfg = Path(a[1]), json.loads(Path(a[2]).read_text(encoding="utf-8"))
    bad = 0
    for sp in cfg["species"]:
        if "sleep_eyes" not in sp or (a[4:] and sp["stem"] not in a[4:]):
            continue
        d = root / sp["stem"]
        if not (d / f"{sp['stem']}.MMD").exists():
            continue
        if a[0] == "check":
            err = check(d, sp["stem"])
            bad += err is not None
            print(f"{sp['stem']}: {err or 'ok'}")
        else:
            print(process(d, sp, a[3], a[0] == "apply"))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
