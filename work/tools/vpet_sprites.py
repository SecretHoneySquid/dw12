# V-pet style sprites for the new species, rendered from the built model (four 15x15 frames: idle, idle 2, attack,
# hit): a black-and-white one for the battle's pixelated status and a colour one for the tournament bracket.
#   python -P -E vpet_sprites.py make <species build dir> <out dir> [STEM ...]   (<out dir>/<STEM>.json, preview.png)
#   python -P -E vpet_sprites.py apply <species build dir> <out dir> [STEM ...]
#   python -P -E vpet_sprites.py veed <dw1 root> <g1 mods dir> <folder> <out dir>   (G1's Veedramon, type 180: make + apply)
# apply writes the black-and-white frames into each species' TIM where no primitive samples and no stored sleep-eye
# frame lies (the build JSON's "sleep_eyes" "reserved", species_eyes.py) (the retail corner u 0xE0,
# v 0x60, 32 x 32, when free, as model.c renderFlatDigimon reads it; else up to four free 15 x 15 spots) with the
# retail palette in CLUT row 15, and records the spots ("flat_uv") for the G13 patch (g13_vpet_patch_sources.py),
# which also uploads the colour frames into the bracket's sheet. Game-derived: keep <out dir> in work/out.
import json
import math
import struct
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_anim as A  # noqa: E402
import dw1_mmd as M  # noqa: E402
import render_preview as R  # noqa: E402
import species_icon as I  # noqa: E402
import tim as T  # noqa: E402

SUPER = 8                       # render at 128 x 128, 8 x 8 render pixels per sprite pixel
BG = (60, 60, 70)               # render_preview's background
SIDE = -math.pi * 0.42          # long bodies: nearly side on, facing left as the V-pet sprites do
THREE_Q = -math.pi * 0.28        # upright ones (taller than long): three-quarter, so the body is not a sliver
FLAT_U, FLAT_V = 0xE0, 0x60     # the flat sprite's 32 x 32 corner of the 256 x 128 texture (model.c)
# the retail flat sprites' palette (every retail TIM's row 15): 0 white, 1 near-black, 2 transparent
FLAT_PALETTE = [0x7FFF, 0x0421] + [0x0000] * 14


def pose_ticks(mmd, n, slot, how):
    """Bone values of `slot` at one tick: "first", "mid" (half way through), or "far" (the tick whose bone places
    stray furthest from its first tick's: the attack's reach, the stun's slump)."""
    idx = mmd.anim.table[slot] if slot < len(mmd.anim.table) else None
    if idx is None or idx < 0:
        return None
    vals = A.play(mmd.anim.anims[idx], n, ticks=90)
    if how == "first":
        return vals[0]
    if how == "mid":
        return vals[len(vals) // 2]
    first = [b[6:9] for b in vals[0]]
    return max(vals, key=lambda v: sum(sum((p - q) ** 2 for p, q in zip(b[6:9], f)) for b, f in zip(v, first)))


def render(d, meta, mmd, tim, vals):
    skel = [tuple(x) for x in meta["skeleton"]]
    pose = [((0, 0, 0), (0, 0, 0), (4096, 4096, 4096))] + [(tuple(b[3:6]), tuple(b[6:9]), tuple(b[0:3])) for b in vals]
    with tempfile.TemporaryDirectory() as tmp:
        M.export_obj(mmd, tim, skel, M.world_matrices(skel, pose), tmp, "s")
        vs, vts, faces, tex = R.load_obj(str(Path(tmp) / "s.obj"))
    return vs, vts, faces, tex


def frames_of(d):
    """The four poses' meshes, rendered in one frame (so the four sprites share a scale and stand on one line)."""
    meta = json.loads((d / f"{d.name}.json").read_text())
    n = meta["bone_count"]
    mmd = M.Mmd.parse((d / f"{d.name}.MMD").read_bytes())
    tim, _ = T.Tim.parse((d / f"{d.name}.TIM").read_bytes(), 0)
    tech = 0x2E + next((i for i, t in enumerate(meta.get("techs") or []) if int(str(t), 0) < 0x3A), 0)
    idle = pose_ticks(mmd, n, 0x21, "first") or pose_ticks(mmd, n, 0x00, "first")
    idle2 = pose_ticks(mmd, n, 0x21, "mid") or pose_ticks(mmd, n, 0x00, "mid")
    attack = pose_ticks(mmd, n, tech, "far") or idle
    hit = pose_ticks(mmd, n, 0x22, "far") or idle
    return [render(d, meta, mmd, tim, v) for v in (idle, idle2, attack, hit)]


def view_of(meshes):
    vs = meshes[0][0]
    height = max(v[1] for v in vs) - min(v[1] for v in vs)
    length = max(v[2] for v in vs) - min(v[2] for v in vs)
    return SIDE if length > height else THREE_Q


def rasterize(meshes, size, yaw):
    """Renders each mesh at size x size in one common frame: [(rgb rows, None where background)]."""
    c, s = math.cos(yaw), math.sin(yaw)
    pts = [(x * c + z * s, y) for vs, *_ in meshes for x, y, z in vs]
    lo_x, hi_x = min(p[0] for p in pts), max(p[0] for p in pts)
    lo_y, hi_y = min(p[1] for p in pts), max(p[1] for p in pts)
    out = []
    for vs, vts, faces, tex in meshes:
        old = R.SIZE
        R.SIZE = size
        try:   # one shared frame: pad each mesh with the union's corners (degenerate faces are not drawn)
            pad = [(lo_x * c, lo_y, lo_x * s), (hi_x * c, hi_y, hi_x * s)]
            img = R.render_view(list(vs) + pad, vts, faces, tex, yaw)
        finally:
            R.SIZE = old
        out.append([[None if tuple(p[:3]) == BG else tuple(p[:3]) for p in row] for row in img])
    return out


def cells(img, box, n):
    """The figure box (x0, y0, side) cut into n x n cells: per cell (coverage, [colours])."""
    x0, y0, side = box
    step = side / n
    grid = []
    for j in range(n):
        row = []
        for i in range(n):
            px = [img[y][x] for y in range(int(y0 + j * step), int(y0 + (j + 1) * step))
                  for x in range(int(x0 + i * step), int(x0 + (i + 1) * step))
                  if 0 <= y < len(img) and 0 <= x < len(img)]
            fg = [p for p in px if p is not None]
            row.append((len(fg) / max(1, len(px)), fg))
        grid.append(row)
    return grid


def figure_box(imgs):
    """One square box around the idle figures with 10 % room (an attack's reach may run off the edge), standing on
    the lowest point of all four."""
    ys = [y for img in imgs[:2] for y, row in enumerate(img) if any(p is not None for p in row)]
    xs = [x for img in imgs[:2] for row in img for x, p in enumerate(row) if p is not None]
    bottom = max(y for img in imgs for y, row in enumerate(img) if any(p is not None for p in row)) + 1
    x0, x1, y0 = min(xs), max(xs) + 1, min(ys)
    side = max(x1 - x0, bottom - y0) * 1.1
    return (x0 - (side - (x1 - x0)) / 2, bottom - side, side)


def inside_share(img, box):
    """The share of a figure's pixels inside the box."""
    x0, y0, side = box
    px = [(x, y) for y, row in enumerate(img) for x, p in enumerate(row) if p is not None]
    return sum(x0 <= x < x0 + side and y0 <= y < y0 + side for x, y in px) / max(1, len(px))


def lum(p):
    return 0.3 * p[0] + 0.59 * p[1] + 0.11 * p[2]


def neighbours(g, y, x):
    return [g[y + dy][x + dx] if 0 <= y + dy < len(g) and 0 <= x + dx < len(g[0]) else None
            for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0))]


def mono(img, box):
    """15 x 15 black-and-white figure: 0 white, 1 black, None empty: the silhouette outlined in black, the darkest
    quarter of its inside black (an isolated black pixel inside white is dropped), stray single pixels removed."""
    grid = cells(img, box, 15)
    fig = [[(sum(map(lum, fg)) / len(fg)) if cov > 0.35 and fg else None for cov, fg in row] for row in grid]
    vals = sorted(v for row in fig for v in row if v is not None)
    thr = vals[len(vals) // 4] if vals else 0
    out = [[None if v is None else (1 if v <= thr else 0) for v in row] for row in fig]
    for y in range(15):
        for x in range(15):
            nb = neighbours(out, y, x)
            if out[y][x] is not None and all(v is None for v in nb):
                out[y][x] = None                                   # a stray pixel
            elif out[y][x] == 1 and all(v == 0 for v in nb):
                out[y][x] = 0                                      # a lone dark speck inside white
    for y in range(15):
        for x in range(15):
            if out[y][x] is not None and any(v is None for v in neighbours(out, y, x)):
                out[y][x] = 1                                      # the outline
    return out


def colour(img, box):
    """13 x 13 colour figure (most common colour per cell, brightened as species_icon does) inside 15 x 15, for an
    outline drawn around it."""
    grid = cells(img, box, 13)
    fig = [[None] * 15 for _ in range(15)]
    for j, row in enumerate(grid):
        for i, (cov, fg) in enumerate(row):
            if cov > 0.4 and fg:
                bins = {}
                for p in fg:
                    bins.setdefault(tuple(v // 24 for v in p), []).append(p)
                b = max(bins.values(), key=len)
                fig[j + 2][i + 1] = I.boost(tuple(sum(p[k] for p in b) // len(b) for k in range(3)))
    return fig


def quantize4(figs, colours=13):
    """Four 15 x 15 colour figures -> one palette (0 transparent, 1 the dark outline, then up to `colours`) and their
    index grids, the outline drawn around each figure."""
    pts = [p for f in figs for row in f for p in row if p is not None]
    boxes = [pts]
    while len(boxes) < colours and any(len(b) > 1 for b in boxes):
        b = max((b for b in boxes if len(b) > 1),
                key=lambda b: max(max(p[k] for p in b) - min(p[k] for p in b) for k in range(3)))
        k = max(range(3), key=lambda k: max(p[k] for p in b) - min(p[k] for p in b))
        b.sort(key=lambda p: p[k])
        boxes.remove(b)
        boxes += [b[:len(b) // 2], b[len(b) // 2:]]
    pal = [(0, 0, 0), (16, 16, 24)] + [tuple(sum(p[k] for p in b) // len(b) for k in range(3)) for b in boxes if b]
    grids = []
    for f in figs:
        g = [[0 if p is None else 2 + min(range(len(pal) - 2), key=lambda i: sum((p[k] - pal[i + 2][k]) ** 2
                                                                                  for k in range(3)))
              for p in row] for row in f]
        for y in range(15):
            for x in range(15):
                if g[y][x] == 0 and any(v is not None and v > 1 for v in neighbours(g, y, x)):
                    g[y][x] = 1
        grids.append(g)
    return grids, pal


def bgr555(c):
    r, g, b = (min(31, v * 31 // 255) for v in c)
    return (b << 10) | (g << 5) | r or 0x0421


def block(grids, empty):
    """Four 15 x 15 grids -> the 32 x 32 block (frames at (0, 0), (16, 0), (0, 16), (16, 16); row and column 15 of
    each frame empty, as the game draws 15 x 15)."""
    out = [[empty] * 32 for _ in range(32)]
    for k, g in enumerate(grids):
        ox, oy = (k % 2) * 16, (k // 2) * 16
        for y in range(15):
            for x in range(15):
                if g[y][x] is not None:
                    out[oy + y][ox + x] = g[y][x]
    return out


def make(d):
    meshes = frames_of(d)
    imgs = rasterize(meshes, 15 * SUPER, view_of(meshes))
    shared = figure_box(imgs)
    # a pose that mostly leaves the idle-sized box (Infermon's lunge, Kiwimon's kick) gets a box of its own
    boxes = [shared if inside_share(img, shared) >= 0.6 else figure_box([img, img]) for img in imgs]
    flat = block([mono(img, box) for img, box in zip(imgs, boxes)], 2)
    grids, pal = quantize4([colour(img, box) for img, box in zip(imgs, boxes)])
    return {"stem": d.name, "flat": flat, "flat_palette": FLAT_PALETTE,
            "bracket": block(grids, 0), "bracket_palette": [0] + [bgr555(c) for c in pal[1:]] + [0] * (16 - len(pal))}


def used_map(mmd):
    """Texels of the 256 x 128 texture that some primitive samples (each triangle rasterized in texture space: a
    texel whose centre is within 0.75 texel of it), and the CLUT rows the primitives use."""
    used, rows = bytearray(256 * 128), set()
    for ob in mmd.tmd.objects:
        for prim in M.decode_prims(ob["prims"]):
            rows.add(((prim["cba"] >> 6) & 0x1FF) - 488)
            uv = [(u, v % 128) for u, v in prim["uvs"]]
            for (x0, y0), (x1, y1), (x2, y2) in [uv[:3]] + ([[uv[1], uv[3], uv[2]]] if len(uv) == 4 else []):
                area = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
                # barycentric w_i times |area| / |edge i| is the distance outside edge i
                edges = [max(1e-6, ((xb - xa) ** 2 + (yb - ya) ** 2) ** 0.5)
                         for (xa, ya), (xb, yb) in (((x1, y1), (x2, y2)), ((x2, y2), (x0, y0)), ((x0, y0), (x1, y1)))]
                for y in range(max(0, min(y0, y1, y2) - 1), min(127, max(y0, y1, y2) + 1) + 1):
                    for x in range(max(0, min(x0, x1, x2) - 1), min(255, max(x0, x1, x2) + 1) + 1):
                        if area:
                            fx, fy = x + 0.5, y + 0.5
                            w0 = ((x1 - fx) * (y2 - fy) - (x2 - fx) * (y1 - fy)) / area
                            w1 = ((x2 - fx) * (y0 - fy) - (x0 - fx) * (y2 - fy)) / area
                            if min(w * abs(area) / e for w, e in zip((w0, w1, 1 - w0 - w1), edges)) < -0.75:
                                continue
                        used[y * 256 + x] = 1
    return used, rows


def flat_places(used):
    """Where the four frames go: the retail corner when all of it is free, else up to four free 15 x 15 spots,
    16-aligned ones first (the game draws a frame as a 15-wide quad from u to u + 15, so u <= 240 and v <= 112)."""
    def free(x, y, size):
        return x >= 0 and y >= 0 and x + size <= 256 and y + size <= 128 and \
            not any(used[(y + j) * 256 + x + i] for j in range(size) for i in range(size))
    if free(FLAT_U, FLAT_V, 32):
        return [(FLAT_U + (k % 2) * 16, FLAT_V + (k // 2) * 16) for k in range(4)]
    taken = bytearray(used)
    places = []
    for x, y in [(x, y) for y in range(0, 113, 16) for x in range(0, 241, 16)] + \
                [(x, y) for y in range(0, 113) for x in range(0, 241)]:   # u + 15 <= 255, v + 0x80 + 15 <= 255
        if len(places) == 4:
            break
        if not any(taken[(y + j) * 256 + x + i] for j in range(15) for i in range(15)):
            places.append((x, y))
            for j in range(15):
                for i in range(15):
                    taken[(y + j) * 256 + x + i] = 1
    return places


# with fewer than four spots, which spot each frame (idle, idle 2, attack, hit) shows
SHARE = {1: [0, 0, 0, 0], 2: [0, 0, 1, 0], 3: [0, 1, 2, 0], 4: [0, 1, 2, 3]}


def apply(d, sprite):
    """Writes the black-and-white frames into the species' TIM (d/<STEM>.TIM) and returns the per-frame (u, v),
    or None when its texture has no free spot."""
    mmd = M.Mmd.parse((d / f"{d.name}.MMD").read_bytes())
    used, rows = used_map(mmd)
    meta_p = d / f"{d.name}.json"   # the sleep's stored eye frames (species_eyes.py) are taken too, and the painted
    meta = json.loads(meta_p.read_text(encoding="utf-8")) if meta_p.exists() else {}   # mouth's (species_mouth_frames.py)
    for x, y, w, h in (meta.get("sleep_eyes", {}).get("reserved", []) + meta.get("mouth_frames", {}).get("reserved", [])):
        for j in range(h):
            used[(y + j) * 256 + x:(y + j) * 256 + x + w] = b"\1" * w
    if 15 in rows:
        sys.exit(f"{d.name}: its primitives use CLUT row 15, the flat sprite's palette")
    places = flat_places(used)
    if not places:
        return None
    frames = [places[k] for k in SHARE[len(places)]]
    path = d / f"{d.name}.TIM"
    raw = path.read_bytes()
    tim, _ = T.Tim.parse(raw, 0)
    w = tim.width_px
    idx = bytearray(tim.indices())
    for k, (u, v) in enumerate(frames):
        if frames.index((u, v)) != k:
            continue
        for y in range(15):
            for x in range(15):
                idx[(v + y) * w + u + x] = sprite["flat"][(k // 2) * 16 + y][(k % 2) * 16 + x]
    tim.image = bytes(idx[i] | (idx[i + 1] << 4) for i in range(0, len(idx), 2))
    clut = bytearray(tim.clut)
    clut[15 * 32:16 * 32] = struct.pack("<16H", *sprite["flat_palette"])
    tim.clut = bytes(clut)
    data = tim.build()
    path.write_bytes(data + raw[len(data):])   # the file's padding kept (a texture slot is 0x4800 B: g3_build's ALLTIM)
    return frames


def preview(sprites, path):
    from PIL import Image, ImageDraw
    out = Image.new("RGB", (8 * 140 + 70, len(sprites) * 70 + 4), (40, 40, 48))
    dr = ImageDraw.Draw(out)
    for r, s in enumerate(sprites):
        dr.text((4, r * 70 + 28), s["stem"], fill=(230, 230, 230))
        for k in range(4):
            for which, (key, pal) in enumerate((("flat", s["flat_palette"]), ("bracket", s["bracket_palette"]))):
                im = Image.new("RGB", (16, 16), (120, 120, 140))
                for y in range(15):
                    for x in range(15):
                        v = s[key][(k // 2) * 16 + y][(k % 2) * 16 + x]
                        c = pal[v]
                        if c:
                            im.putpixel((x, y), ((c & 31) * 255 // 31, ((c >> 5) & 31) * 255 // 31,
                                                 ((c >> 10) & 31) * 255 // 31))
                out.paste(im.resize((64, 64), Image.NEAREST), (70 + which * 4 * 70 + k * 70 + (which * 20), r * 70 + 3))
    out.save(path)


def veed_folder(dw1, g1_mods, root):
    """<root>/VEED as a species folder from G1's Veedramon (VEED.MMD, ALLTIM slot 180, Greymon's skeleton), rewritten
    from G1's files each time; g3_build.py takes its VEED.TIM (with the flat sprite) for slot 180."""
    d = Path(root) / "VEED"
    d.mkdir(parents=True, exist_ok=True)
    (d / "VEED.MMD").write_bytes((Path(g1_mods) / "VEED.MMD").read_bytes())
    alltim = (Path(g1_mods) / "ALLTIM.TIM").read_bytes()
    (d / "VEED.TIM").write_bytes(alltim[180 * T.ALLTIM_SLOT:181 * T.ALLTIM_SLOT])
    stem, bones, skn = M.load_types(dw1)[5]
    (d / "VEED.json").write_text(json.dumps({"stem": "VEED", "bone_count": bones, "skeleton": M.load_skeleton(dw1, skn)}))


def main():
    a = sys.argv[1:]
    if a[:1] == ["veed"] and len(a) == 5:
        veed_folder(Path(a[1]), a[2], a[3])
        a = ["make", a[3], a[4], "VEED"]
        main_with(a)
        a[0] = "apply"
    elif len(a) < 3 or a[0] not in ("make", "apply"):
        sys.exit("usage: vpet_sprites.py make|apply <species build dir> <out dir> [STEM ...]\n"
                 "       vpet_sprites.py veed <dw1 root> <g1 mods dir> <folder> <out dir>   (G1's Veedramon, type 180)")
    main_with(a)


def main_with(a):
    root, out = Path(a[1]), Path(a[2])
    out.mkdir(parents=True, exist_ok=True)
    dirs = [d for d in sorted(root.iterdir()) if (d / f"{d.name}.MMD").exists() and (not a[3:] or d.name in a[3:])]
    if a[0] == "make":
        for d in dirs:
            sp = make(d)
            (out / f"{d.name}.json").write_text(json.dumps(sp), encoding="utf-8")
            print(f"{d.name}: sprites made")
        preview([json.loads(p.read_text(encoding="utf-8")) for p in sorted(out.glob("*.json"))], out / "preview.png")
        return
    for d in dirs:
        jp = out / f"{d.name}.json"
        if not jp.exists():
            continue
        sp = json.loads(jp.read_text(encoding="utf-8"))
        sp["flat_uv"] = apply(d, sp)
        jp.write_text(json.dumps(sp), encoding="utf-8")
        print(f"{d.name}: flat sprite " + (f"at {sp['flat_uv']}" if sp["flat_uv"] else "NOT placed (no free texels)"))


if __name__ == "__main__":
    main()
