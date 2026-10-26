# Build a new one-mesh DW1 species on a 3-bone baby skeleton (Botamon's): an OBJ or GLB model with its texture, or a DW1 type's own model and texture, with a template's animations copied as they are; writes the MMD, ALLTIM slot and meta JSON like dw1_new_species.py.
#   python dw1_species_rigid.py <dw1 disks/us> <dw1 decomp root> <template type> <STEM> <out dir> --name NAME
#          (--obj FILE.obj --texture FILE.png | --glb FILE.glb | --model TYPE) [--size 1.0] [--yaw DEG] [--raise-template TYPE] [--tris N] [--multi-palette]
# --obj / --glb (a binary glTF: its parts in their rest pose, its first texture; outline shells dropped; --tris: decimated to about N, mesh_decimate.py): the mesh is turned to DW1's axes (y down, facing -z), scaled to the template mesh's width (times --size), set
# on the template mesh's floor line and wound like DW1's triangles; its texture becomes two 16-colour palettes (rows 0
# and 1, chosen per triangle; texels both palettes use keep the same colour in both). --model: that type's mesh and
# texture as they are. --raise-template: the type whose care data (RAISE_DATA) the patcher copies instead of the template's.
import json
import math
import re
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
import dw1_mmd as M  # noqa: E402
import tim as T  # noqa: E402

CBA_BASE = 0x7A00   # DW1 CLUT row 0 at (0, 488); the game moves it to the Digimon's own CLUT column
SHARED = 8          # palette-0 colours palette 1 repeats at the same indices (the body colour next to eyes etc.)
SPLIT = 40.0        # a triangle needs palette 1 when its texels lie this far (RGB) from the whole-texture palette
MAX_MMD = 0x18800


def opt(a, k, d=None):
    return a[a.index(k) + 1] if k in a else d


def mesh_of(tmd, skel):
    """(vertices, object) of the single mesh object (on bone 2 of the baby skeleton)."""
    if len(tmd.objects) != 1 or skel[2][0] != 0:
        raise SystemExit("expected one mesh object on bone 2")
    o = tmd.objects[0]
    return [struct.unpack_from("<3h", tmd.vpool, (o["v_index"] + k) * 8) for k in range(o["nv"])], o


def template_techs(dw1, typ):
    """The template's tech list (DIGIMON_DATA moves[16], 0xff = none) from src/main/main.c."""
    main_c = (Path(dw1) / "src/main/main.c").read_text(encoding="utf-8")
    rows = main_c.split("DIGIMON_PARA_NAME(")[1:]
    block = re.search(r"\{\s*((?:0x[0-9a-f]{2},\s*){16})\}", rows[typ])
    return [int(x, 16) for x in re.findall(r"0x[0-9a-f]{2}", block.group(1)) if int(x, 16) != 0xFF]


def load_obj(path):
    v, vt, vn, tris = [], [], [], []
    for line in Path(path).read_text().splitlines():
        p = line.split()
        if not p:
            continue
        if p[0] == "v":
            v.append([float(x) for x in p[1:4]])
        elif p[0] == "vt":
            vt.append([float(x) for x in p[1:3]])
        elif p[0] == "vn":
            vn.append([float(x) for x in p[1:4]])
        elif p[0] == "f":
            ref = [[int(x) - 1 if x else -1 for x in (c.split("/") + ["", ""])[:3]] for c in p[1:]]
            for i in range(1, len(ref) - 1):   # fan polygons into triangles
                tris.append([ref[0], ref[i], ref[i + 1]])
    return np.array(v), np.array(vt), np.array(vn) if vn else None, tris


def _quat(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def load_glb(path):
    """A binary glTF's meshes in their rest pose (node transforms applied; skins and animations ignored) as
    load_obj's (v, vt, vn, tris), and its first base-colour texture as an RGB image."""
    import io
    b = Path(path).read_bytes()
    if b[:4] != b"glTF":
        raise SystemExit(f"{path}: not a binary glTF")
    off, chunks = 12, []
    while off < len(b):
        n, kind = struct.unpack_from("<I4s", b, off)
        chunks.append((kind, b[off + 8:off + 8 + n]))
        off += 8 + n
    js, binary = json.loads(chunks[0][1]), chunks[1][1]

    def view(i):
        bv = js["bufferViews"][i]
        return binary[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]

    def accessor(i):
        a = js["accessors"][i]
        width = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[a["type"]]
        dt = {5126: np.float32, 5125: np.uint32, 5123: np.uint16, 5121: np.uint8}[a["componentType"]]
        bv = js["bufferViews"][a["bufferView"]]
        start = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
        stride = bv.get("byteStride", 0) or width * np.dtype(dt).itemsize
        raw = np.frombuffer(binary, dtype=np.uint8, count=stride * (a["count"] - 1) + width * np.dtype(dt).itemsize,
                            offset=start)
        rows = np.lib.stride_tricks.as_strided(raw, (a["count"], width * np.dtype(dt).itemsize), (stride, 1))
        return np.frombuffer(rows.copy().tobytes(), dtype=dt).reshape(a["count"], width)

    def local(n):
        if "matrix" in n:
            return np.array(n["matrix"], dtype=np.float64).reshape(4, 4).T
        m = np.eye(4)
        m[:3, :3] = _quat(n.get("rotation", [0, 0, 0, 1])) @ np.diag(n.get("scale", [1, 1, 1]))
        m[:3, 3] = n.get("translation", [0, 0, 0])
        return m

    v, vt, vn, tris = [], [], [], []

    def walk(i, parent):
        n = js["nodes"][i]
        world = parent @ local(n)
        if "mesh" in n:
            nm = np.linalg.inv(world[:3, :3]).T
            for prim in js["meshes"][n["mesh"]]["primitives"]:
                at = prim["attributes"]
                mat = js["materials"][prim["material"]].get("name") if "material" in prim else None
                if prim.get("mode", 4) != 4 or "TEXCOORD_0" not in at or mat == "MTR_line01":
                    continue   # untextured parts and the black outline shell of Bandai rips (MTR_line01)
                pos = accessor(at["POSITION"]).astype(np.float64)
                nor = accessor(at["NORMAL"]).astype(np.float64)
                uv = accessor(at["TEXCOORD_0"]).astype(np.float64)
                idx = accessor(prim["indices"]).ravel()
                base = len(v)
                v.extend((pos @ world[:3, :3].T + world[:3, 3]).tolist())
                vn.extend((nor @ nm.T).tolist())
                vt.extend([[u, 1 - w] for u, w in uv])   # glTF v runs down the image, OBJ's up
                for k in range(0, len(idx) - 2, 3):
                    tris.append([[base + int(idx[k + j])] * 3 for j in range(3)])
        for c in n.get("children", []):
            walk(c, world)

    for r in js["scenes"][js.get("scene", 0)]["nodes"]:
        walk(r, np.eye(4))
    img = js["images"][js["textures"][js["materials"][0]["pbrMetallicRoughness"]["baseColorTexture"]["index"]]["source"]]
    tex = Image.open(io.BytesIO(view(img["bufferView"]))).convert("RGB")
    return np.array(v), np.array(vt), np.array(vn), tris, tex


def to5(c):
    """RGB 0..255 -> BGR555; pure black gets the STP bit (0x0000 is transparent on the PS1)."""
    r, g, b = (int(round(x)) >> 3 for x in c)
    w = r | (g << 5) | (b << 10)
    return w or 0x8000


def from5(w):
    return [((w >> s) & 31) * 255 / 31 for s in (0, 5, 10)]


def median_cut(px, n):
    """n colours (float RGB) for the pixels px (k x 3) by median cut on the widest channel."""
    if len(px) == 0:
        return []
    boxes = [px]
    while len(boxes) < n:
        i = max(range(len(boxes)), key=lambda j: (np.ptp(boxes[j], axis=0).max() if len(boxes[j]) > 1 else -1))
        b = boxes[i]
        if len(b) < 2:
            break
        ch = int(np.argmax(np.ptp(b, axis=0)))
        b = b[np.argsort(b[:, ch], kind="stable")]
        boxes[i:i + 1] = [b[:len(b) // 2], b[len(b) // 2:]]
    return [b.mean(axis=0) for b in boxes]


def nearest(px, pal):
    d = ((px[:, None, :] - np.array(pal)[None, :, :]) ** 2).sum(-1)
    return d.argmin(1), np.sqrt(d.min(1))


def footprint(uv, w, h):
    """Texels (y, x) a triangle with texel-space UVs samples, one texel of margin."""
    xs, ys = [p[0] for p in uv], [p[1] for p in uv]
    x0, x1 = max(int(min(xs)) - 1, 0), min(int(max(xs)) + 2, w)
    y0, y1 = max(int(min(ys)) - 1, 0), min(int(max(ys)) + 2, h)
    (ax, ay), (bx, by), (cx, cy) = uv
    d = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
    out = []
    for y in range(y0, y1):
        for x in range(x0, x1):
            if abs(d) < 1e-9:
                out.append((y, x))
                continue
            px, py = x + 0.5, y + 0.5
            l0 = ((by - cy) * (px - cx) + (cx - bx) * (py - cy)) / d
            l1 = ((cy - ay) * (px - cx) + (ax - cx) * (py - cy)) / d
            l2 = 1 - l0 - l1
            m = 1.5 / max(abs(d) ** 0.5, 1)   # about one texel of margin
            if l0 >= -m and l1 >= -m and l2 >= -m:
                out.append((y, x))
    return out


def two_palettes(img, tri_uvs):
    """Indices (h x w), 16-entry palettes 0 and 1 (BGR555), and each triangle's palette row."""
    h, w, _ = img.shape
    rgb = img.reshape(-1, 3).astype(np.float64)
    feet = [footprint(uv, w, h) for uv in tri_uvs]
    used = sorted({p for f in feet for p in f})
    flat = np.array([y * w + x for y, x in used])
    whole = median_cut(rgb[flat], 16)
    rows = []
    for f in feet:
        idx = np.array([y * w + x for y, x in f]) if f else flat[:1]
        _, dist = nearest(rgb[idx], whole)
        rows.append(1 if np.percentile(dist, 95) > SPLIT else 0)
    users = {}
    for f, r in zip(feet, rows):
        for p in f:
            users.setdefault(p, set()).add(r)
    only0 = np.array([y * w + x for (y, x), s in users.items() if s == {0}], dtype=int)
    only1 = np.array([y * w + x for (y, x), s in users.items() if s == {1}], dtype=int)
    both = np.array([y * w + x for (y, x), s in users.items() if s == {0, 1}], dtype=int)
    in1 = np.concatenate([only1, both])
    # palette 0: the body (texels of palette-0 triangles). Palette 1 starts with the palette-0 colours its own triangles
    # use most (the body colour around an eye), at the same indices, so the colour matches across the seam; its other
    # entries go to what palette 0 renders badly (eyes, ears, mouth). Texels both use take only those shared entries.
    pal0 = median_cut(rgb[np.concatenate([only0, both])], 16)
    pal0 = [from5(to5(c)) for c in pal0] + [[0, 0, 0]] * (16 - len(pal0))
    k0, d0 = nearest(rgb[in1], pal0) if len(in1) else (np.zeros(0, int), np.zeros(0))
    counts = np.bincount(k0[d0 <= SPLIT / 2], minlength=16)
    keep = [int(i) for i in np.argsort(-counts, kind="stable")[:SHARED] if counts[i] > 0]
    pal0 = [pal0[i] for i in keep] + [c for i, c in enumerate(pal0) if i not in keep]
    shared = pal0[:len(keep)]
    if len(in1):
        _, d = nearest(rgb[in1], shared) if shared else (None, np.full(len(in1), 1e9))
        rest = in1[d > SPLIT / 2]
        extra = median_cut(rgb[rest], 16 - len(shared)) if len(rest) else []
    else:
        extra = []
    pal1 = shared + [from5(to5(c)) for c in extra]
    pal1 += [shared[0] if shared else [0, 0, 0]] * (16 - len(pal1))
    index = np.zeros(h * w, dtype=np.uint8)
    err = []
    for group, pal, n in ((only0, pal0, 16), (only1, pal1, 16), (both, pal0, len(shared))):
        if len(group):
            k, d = nearest(rgb[group], pal[:n])
            index[group] = k
            err.append(d)
    words = [[to5(c) for c in pal0], [to5(c) for c in pal1]]
    mean_err = float(np.concatenate(err).mean()) if err else 0.0
    return index.reshape(h, w), words, rows, mean_err


def build_from_obj(a, tmpl_verts, tsb):
    if "--glb" in a:
        v, vt, vn, tris, img = load_glb(opt(a, "--glb"))
    else:
        v, vt, vn, tris = load_obj(opt(a, "--obj"))
        img = Image.open(opt(a, "--texture")).convert("RGB")
    if opt(a, "--tris") and len(tris) > int(opt(a, "--tris")):   # fewer triangles (mesh_decimate.py); one index per corner
        import mesh_decimate as MD
        if any(len(set(c)) > 1 for t in tris for c in t):
            raise SystemExit("--tris needs one shared index per corner (a GLB); this OBJ indexes v / vt / vn apart")
        d = MD.decimate(np.asarray(v), np.array([[c[0] for c in t] for t in tris]), int(opt(a, "--tris")),
                        uv=np.asarray(vt), normals=np.asarray(vn))
        v, vt = d["pos"], d["uv"]
        vn = d["normals"] if d.get("normals") is not None else np.asarray(vn)[d["source"]]
        tris = [[[int(i)] * 3 for i in t] for t in d["tris"]]
    multi = "--multi-palette" in a   # tex_palettes.py: the whole 256 x 128 slot, up to 15 palettes chosen per triangle
    k = min(1.0, 128 / img.height, 256 / img.width)   # DW1 Digimon textures are at most 256 x 128
    if multi:
        img = img.resize((256, 128), Image.LANCZOS)
    elif k < 1:
        img = img.resize((max(1, int(img.width * k)), max(1, int(img.height * k))), Image.LANCZOS)
    tex = np.asarray(img)
    th, tw, _ = tex.shape
    rot = np.diag([1.0, -1.0, -1.0])   # 180 degrees about x: y up -> y down, facing +z -> facing -z
    yaw = math.radians(float(opt(a, "--yaw", "0")))   # first turned about the source's up axis (a model facing -z: 180)
    rot = rot @ np.array([[math.cos(yaw), 0, math.sin(yaw)], [0, 1, 0], [-math.sin(yaw), 0, math.cos(yaw)]])
    p = v @ rot.T
    tv = np.array(tmpl_verts, dtype=np.float64)
    scale = (np.ptp(tv[:, 0]) / np.ptp(p[:, 0])) * float(opt(a, "--size", "1"))
    p *= scale
    p[:, 0] -= (p[:, 0].max() + p[:, 0].min()) / 2
    p[:, 2] += (tv[:, 2].max() + tv[:, 2].min()) / 2 - (p[:, 2].max() + p[:, 2].min()) / 2
    p[:, 1] += tv[:, 1].max() - p[:, 1].max()      # same floor line (y down: the largest y is the bottom)
    if vn is None:
        raise SystemExit("the OBJ needs vertex normals (vn)")
    n = vn @ rot.T
    n /= np.linalg.norm(n, axis=1, keepdims=True).clip(1e-9)
    # one TMD vertex / normal per OBJ index
    vpool = b"".join(struct.pack("<4h", *[int(round(c)) for c in q], 0) for q in p)
    npool = b"".join(struct.pack("<4h", *[int(round(c * 4096)) for c in q], 0) for q in n)
    tri_uvs = [[(vt[c[1]][0] * tw, (1 - vt[c[1]][1]) * th) for c in t] for t in tris]
    if multi:
        import tex_palettes as TP
        r = TP.build(tex, tri_uvs)
        index, words, rows = np.asarray(r["index"]), [list(w) for w in r["words"]], list(r["tri_palette"])
        err = float(r["error"]["core"]["mean"]) if isinstance(r["error"].get("core"), dict) else 0.0
    else:
        index, words, rows, err = two_palettes(tex, tri_uvs)
    prims, flipped = bytearray(), 0
    for t, uv, row in zip(tris, tri_uvs, rows):
        a0, b0, c0 = (p[c[0]] for c in t)
        cross = np.cross(b0 - a0, c0 - a0)
        if np.dot(cross, sum(n[c[2]] for c in t)) > 0:   # DW1 winds front faces so that this is negative
            t, uv = [t[0], t[2], t[1]], [uv[0], uv[2], uv[1]]
            flipped += 1
        q = [(min(max(int(round(u - 0.5)), 0), tw - 1), min(max(int(round(w_ - 0.5)), 0), th - 1)) for u, w_ in uv]
        cba = CBA_BASE + 64 * row
        prims += bytes((9, 6, 0, 0x34)) + struct.pack("<BBH BBH BBH", q[0][0], q[0][1], cba, q[1][0], q[1][1], tsb,
                                                      q[2][0], q[2][1], 0)
        prims += struct.pack("<6H", *[x for c in t for x in (c[2], c[0])])
    obj = {"prims": bytes(prims), "nprims": len(tris), "v_index": 0, "nv": len(p), "n_index": 0, "nn": len(n), "scale": 0}
    image = np.zeros((128, 256), dtype=np.uint8)
    image[:th, :tw] = index
    flat = image.reshape(-1)
    packed = bytes(int(flat[i]) | (int(flat[i + 1]) << 4) for i in range(0, len(flat), 2))
    clut = words + [words[0]] * (16 - len(words))
    info = {"source": str(opt(a, "--glb") or opt(a, "--obj")), "texture": f"{tw}x{th}", "triangles": len(tris), "palettes": len(words),
            "palette_1_triangles": sum(1 for r in rows if r == 1),
            "rewound": flipped, "scale": round(scale, 2), "texture_error": round(err, 2)}
    return obj, bytes(vpool), bytes(npool), packed, clut, info


def main():
    a = sys.argv[1:]
    if len(a) < 5 or "--name" not in a or sum(k in a for k in ("--obj", "--glb", "--model")) != 1:
        sys.exit("".join(open(__file__).readlines()[1:3]))
    disk, dw1, tmpl, stem, out = Path(a[0]), Path(a[1]), int(a[2], 0), a[3].upper(), Path(a[4])
    types = M.load_types(dw1)
    tstem, tbones, tskel_name = types[tmpl]
    if tbones != 3 or tskel_name != "SKELETON_BOTAMON":
        raise SystemExit(f"template {tmpl} ({tstem}) is not on the 3-bone baby skeleton")
    skel = M.load_skeleton(dw1, tskel_name)
    tmmd = M.Mmd.parse(M.mmd_path(disk, tmpl, tstem).read_bytes())
    alltim = (disk / "CHDAT/ALLTIM.TIM").read_bytes()
    base_tim, _ = T.read_alltim_slot(alltim, tmpl)
    tverts, tobj = mesh_of(tmmd.tmd, skel)
    tsb = M.decode_prims(tobj["prims"])[0]["tsb"]

    if "--model" in a:
        src = int(opt(a, "--model"), 0)
        sstem, sbones, sskel = types[src]
        if sbones != 3 or sskel != "SKELETON_BOTAMON":
            raise SystemExit(f"type {src} ({sstem}) is not on the 3-bone baby skeleton")
        smmd = M.Mmd.parse(M.mmd_path(disk, src, sstem).read_bytes())
        mesh_of(smmd.tmd, skel)
        tmd = smmd.tmd
        stim, _ = T.read_alltim_slot(alltim, src)
        rows = [stim.clut[i:i + 32] for i in range(0, len(stim.clut), 32)][:16]
        clut_bytes = b"".join(rows + [rows[0]] * (16 - len(rows)))
        # its own idle animation's texture copies (eye frames) are baked in: the template's animations replace its own
        # (and g3_build drops theirs). An op is (x << 8 | y) of source, (w << 8 | h) and destination, x and w in
        # 16-bit units (anim.c case 0x3000).
        image, stride = bytearray(stim.image), stim.image_rect[2] * 2
        baked = 0
        for op in M.decode_anim(smmd.anim.anims[smmd.anim.table[0]], 3)["ops"]:
            if op[0] == "texmove":
                (sx, sy), (w, h), (dx, dy) = ((v >> 8, v & 0xFF) for v in op[2:5])
                block = [bytes(image[(sy + y) * stride + sx * 2:(sy + y) * stride + (sx + w) * 2]) for y in range(h)]
                for y, line in enumerate(block):
                    image[(dy + y) * stride + dx * 2:(dy + y) * stride + (dx + w) * 2] = line
                baked += 1
        tim = T.Tim(0, base_tim.image_rect, bytes(image), base_tim.clut_rect[:2] + (16, 16), clut_bytes, base_tim.flag_bits)
        info = {"source": f"type {src} ({sstem})", "palettes": len(rows), "baked_texture_copies": baked}
    else:
        obj, vpool, npool, packed, clut, info = build_from_obj(a, tverts, tsb)
        tmd = M.Tmd(tmmd.tmd.tid, tmmd.tmd.flags, [obj], vpool, npool)
        clut_bytes = b"".join(struct.pack("<16H", *row) for row in clut)
        tim = T.Tim(0, base_tim.image_rect, packed, base_tim.clut_rect[:2] + (16, 16), clut_bytes, base_tim.flag_bits)

    mmd = M.Mmd(tmd, M.AnimBlock(list(tmmd.anim.table), list(tmmd.anim.anims)))
    data = mmd.build()
    if len(data) > MAX_MMD:
        raise SystemExit(f"MMD {len(data)} B > {MAX_MMD}")
    if M.Mmd.parse(data).build() != data:
        raise SystemExit("MMD does not parse back")

    # size data for DIGIMON_DATA from the idle pose (DW1 y is down), as dw1_new_species.py
    pose = M.bind_pose(tmmd.anim.anims[tmmd.anim.table[0]], tbones)
    w = M.world_matrices(skel, pose)
    verts, _ = mesh_of(tmd, skel)
    r, t = w[2]
    pts = [[sum(r[i][k] * v[k] for k in range(3)) + t[i] for i in range(3)] for v in verts]
    height = int(round(max(-q[1] for q in pts)))
    radius = int(round(max(math.hypot(q[0], q[2]) for q in pts) * 0.6))
    techs = template_techs(dw1, tmpl)

    out.mkdir(parents=True, exist_ok=True)
    (out / f"{stem}.MMD").write_bytes(data)
    (out / f"{stem}.TIM").write_bytes(T.build_alltim_slot(tim))
    meta = {"stem": stem, "name": opt(a, "--name"), "template": tmpl, "bone_count": 3, "skeleton": skel,
            "tech_anchors": [], "height": height, "radius": radius, "mmd_size": len(data),
            "anim_slots": sum(1 for x in mmd.anim.table if x is not None), "unique_anims": len(mmd.anim.anims),
            "palettes": info.get("palettes", 2), "techs": techs, "tech_positions": list(range(len(techs))),
            "efe_bones": [], "condition_fx": [0, -(height + 24), 0, 0], "rigid": info}
    if "--raise-template" in a:
        meta["raise_template"] = int(opt(a, "--raise-template"), 0)
    (out / f"{stem}.json").write_text(json.dumps(meta, indent=1))
    M.export_obj(mmd, tim, skel, w, out / "preview", f"{stem.lower()}_idle")
    print(f"{meta['name']} -> {stem}: template {tstem}, {len(tmd.objects[0]['prims'])} B of prims, MMD {len(data)} B, "
          f"height {height} radius {radius}, techs {[hex(x) for x in techs]}; {info}")


if __name__ == "__main__":
    main()
