# Renders a glTF scene (.glb, or .gltf with its .bin / images; a model the user supplies) into a DW1 screen's picture: the screen's camera, the model set on its ground (size, turn, place), base-colour texture with soft sun shading, z-buffered and supersampled; writes an RGBA PNG for map_kitbash's "renders" (alpha = coverage).
#   python glb_render.py <model.glb> <out.png> --view top|front|side [--size 900] [--cut-below Y]   overview, model units
#   python glb_render.py <model.glb> <out.png> --screen N --at X Z --yaw DEG --scale S [--ground Y] [--cut-below Y]
#                         [--keep x0 z0 x1 z1 ...] [--box x0 y0 x1 y1] [--ss 3] [--light 0.35]
# --screen: DW1 world units; the model's height --ground (its own y, up) stands on the screen's ground; --at is where
# its origin lands (world x, z), --yaw turns it (degrees, about the vertical), --scale is world units per model unit.
# --cut-below drops triangles wholly under that model height; --keep (repeatable) keeps only triangles whose middle is in
# one of the boxes (model x, z). --box crops the overview to model x0..x1, z0..z1 (top) or
# x, y (front / side). Colour factors are linear (glTF) and shown as sRGB. The model is data: only parsed here (numpy,
# PIL for its PNG / JPEG textures; files it refers to are read only from beside it), never run.
import base64
import io
import json
import math
import struct
import sys
from pathlib import Path
from urllib.parse import unquote

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dw1_map as M  # noqa: E402

KINDS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
TYPES = {5126: np.float32, 5125: np.uint32, 5123: np.uint16, 5121: np.uint8, 5122: np.int16, 5120: np.int8}


def _quat(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def _uri_bytes(base, uri, path):
    """A buffer / image the glTF refers to: a data: URI, or a file next to the model (never a URL)."""
    if uri.startswith("data:"):
        return base64.b64decode(uri.split(",", 1)[1])
    rel = Path(unquote(uri))
    if "://" in uri or rel.is_absolute() or rel.drive:
        sys.exit(f"{path}: refers to {uri}; only files next to the model are read")
    return (base / rel).read_bytes()


def load(path):
    """The scene's triangles with node transforms applied: {"v": (n, 3) positions (y up), "n": normals, "uv": base
    colour texture coordinates, "tris": (m, 3), "mat": (m,) material per triangle, "tex": {material: RGB array},
    "factor": {material: RGBA}}. Binary .glb or .gltf JSON; buffers and images inside, in data: URIs or in files
    next to the model; KHR_texture_transform on the base colour texture is applied to "uv"."""
    b = Path(path).read_bytes()
    base, glb_bin = Path(path).resolve().parent, None
    if b[:4] == b"glTF":
        if struct.unpack_from("<I", b, 4)[0] != 2:
            sys.exit(f"{path}: not glTF 2")
        off, chunks = 12, {}
        while off + 8 <= len(b):
            n, kind = struct.unpack_from("<I4s", b, off)
            chunks[kind] = b[off + 8:off + 8 + n]
            off += 8 + n
        js, glb_bin = json.loads(chunks[b"JSON"]), chunks.get(b"BIN\x00", b"")
    else:
        try:
            js = json.loads(b.decode("utf-8-sig"))
        except ValueError:
            sys.exit(f"{path}: neither a binary glTF nor glTF JSON")
        if not str(js.get("asset", {}).get("version", "")).startswith("2"):
            sys.exit(f"{path}: not glTF 2")
    buffers = [glb_bin if "uri" not in bf and glb_bin is not None else _uri_bytes(base, bf["uri"], path)
               for bf in js.get("buffers", [])]

    def view(i):
        bv = js["bufferViews"][i]
        return buffers[bv.get("buffer", 0)][bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]

    def accessor(i):
        a = js["accessors"][i]
        width, dt = KINDS[a["type"]], np.dtype(TYPES[a["componentType"]])
        bv = js["bufferViews"][a["bufferView"]]
        binary = buffers[bv.get("buffer", 0)]
        start = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
        stride = bv.get("byteStride", 0) or width * dt.itemsize
        rows = np.lib.stride_tricks.as_strided(np.frombuffer(binary, np.uint8, offset=start,
                                                             count=stride * (a["count"] - 1) + width * dt.itemsize),
                                               (a["count"], width * dt.itemsize), (stride, 1))
        out = np.frombuffer(rows.copy().tobytes(), dt).reshape(a["count"], width).astype(np.float64)
        if a.get("normalized"):
            out /= float(np.iinfo(dt).max)
        return out

    def local(n):
        if "matrix" in n:
            return np.array(n["matrix"], np.float64).reshape(4, 4).T
        m = np.eye(4)
        m[:3, :3] = _quat(n.get("rotation", [0, 0, 0, 1])) @ np.diag(n.get("scale", [1, 1, 1]))
        m[:3, 3] = n.get("translation", [0, 0, 0])
        return m

    vs, ns, uvs, ts, ms, count = [], [], [], [], [], [0]

    def walk(i, parent):
        node = js["nodes"][i]
        world = parent @ local(node)
        if "mesh" in node:
            nm = np.linalg.inv(world[:3, :3]).T
            for prim in js["meshes"][node["mesh"]]["primitives"]:
                if prim.get("mode", 4) != 4:
                    continue
                at, mat = prim["attributes"], prim.get("material", -1)
                info = js["materials"][mat].get("pbrMetallicRoughness", {}).get("baseColorTexture", {}) \
                    if mat >= 0 else {}
                xf = info.get("extensions", {}).get("KHR_texture_transform", {})
                tc = xf.get("texCoord", info.get("texCoord", 0))
                pos = accessor(at["POSITION"])
                vs.append(pos @ world[:3, :3].T + world[:3, 3])
                nor = accessor(at["NORMAL"]) @ nm.T if "NORMAL" in at else np.zeros_like(pos)
                ns.append(nor / np.maximum(np.linalg.norm(nor, axis=1, keepdims=True), 1e-9))
                uv = accessor(at[f"TEXCOORD_{tc}"]) if f"TEXCOORD_{tc}" in at else np.zeros((len(pos), 2))
                if xf:   # KHR_texture_transform: offset + rotation . (scale * uv)
                    (su, sv), (ou, ov), r = xf.get("scale", [1, 1]), xf.get("offset", [0, 0]), xf.get("rotation", 0)
                    c, s = math.cos(r), math.sin(r)
                    uv = np.stack([ou + c * su * uv[:, 0] + s * sv * uv[:, 1],
                                   ov - s * su * uv[:, 0] + c * sv * uv[:, 1]], 1)
                uvs.append(uv)
                idx = accessor(prim["indices"]).ravel().astype(np.int64) if "indices" in prim else np.arange(len(pos))
                ts.append(idx[:len(idx) // 3 * 3].reshape(-1, 3) + count[0])
                ms.append(np.full(len(ts[-1]), mat))
                count[0] += len(pos)
        for c in node.get("children", []):
            walk(c, world)

    for r in js["scenes"][js.get("scene", 0)]["nodes"]:
        walk(r, np.eye(4))
    tex, factor = {}, {}
    for k, m in enumerate(js.get("materials", [])):
        pbr = m.get("pbrMetallicRoughness", {})
        factor[k] = np.array(pbr.get("baseColorFactor", [1, 1, 1, 1]))
        if "baseColorTexture" in pbr:
            src = js["textures"][pbr["baseColorTexture"]["index"]]["source"]
            im = js["images"][src]
            img = Image.open(io.BytesIO(view(im["bufferView"]) if "bufferView" in im else _uri_bytes(base, im["uri"], path)))
            tex[k] = np.asarray(img.convert("RGB"), np.float32) / 255
    return {"v": np.concatenate(vs), "n": np.concatenate(ns), "uv": np.concatenate(uvs),
            "tris": np.concatenate(ts), "mat": np.concatenate(ms), "tex": tex, "factor": factor}


def rasterize(sx, sy, sz, tris, w, h, near=1e-6):
    """Nearest triangle per pixel of a w x h picture (pixel centres at +0.5): (triangle or -1, perspective-correct
    barycentrics b1, b2). sx, sy: vertex pixel positions; sz: view depth (> near)."""
    zbuf = np.full(w * h, np.inf)
    tid = np.full(w * h, -1, np.int64)
    bb1, bb2 = np.zeros(w * h), np.zeros(w * h)
    a, b, c = tris[:, 0], tris[:, 1], tris[:, 2]
    x0, y0, x1, y1, x2, y2 = sx[a], sy[a], sx[b], sy[b], sx[c], sy[c]
    xmin = np.ceil(np.minimum(np.minimum(x0, x1), x2) - 0.5).clip(0, w - 1).astype(np.int64)
    xmax = np.floor(np.maximum(np.maximum(x0, x1), x2) - 0.5).clip(-1, w - 1).astype(np.int64)
    ymin = np.ceil(np.minimum(np.minimum(y0, y1), y2) - 0.5).clip(0, h - 1).astype(np.int64)
    ymax = np.floor(np.maximum(np.maximum(y0, y1), y2) - 0.5).clip(-1, h - 1).astype(np.int64)
    area = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
    ok = (sz[a] > near) & (sz[b] > near) & (sz[c] > near) & (xmin <= xmax) & (ymin <= ymax) & (np.abs(area) > 1e-12)
    size = np.maximum(xmax - xmin, ymax - ymin) + 1
    s = 1
    while ok.any():
        sel = np.nonzero(ok & (size <= s))[0]
        ok[sel] = False
        dx, dy = (g.ravel() for g in np.meshgrid(np.arange(s), np.arange(s)))
        for k in range(0, len(sel), max(1, 4_000_000 // (s * s))):
            i = sel[k:k + max(1, 4_000_000 // (s * s))]
            px, py = xmin[i, None] + dx, ymin[i, None] + dy
            cx, cy = px + 0.5, py + 0.5
            ar = area[i, None]
            w0 = ((x1[i, None] - cx) * (y2[i, None] - cy) - (x2[i, None] - cx) * (y1[i, None] - cy)) / ar
            w1 = ((x2[i, None] - cx) * (y0[i, None] - cy) - (x0[i, None] - cx) * (y2[i, None] - cy)) / ar
            w2 = 1 - w0 - w1
            m = (w0 >= 0) & (w1 >= 0) & (w2 >= 0) & (px <= xmax[i, None]) & (py <= ymax[i, None])
            za, zb, zc = sz[a[i], None], sz[b[i], None], sz[c[i], None]
            iz = w0 / za + w1 / zb + w2 / zc
            pix, z = (py * w + px)[m], (1 / iz)[m]
            t = np.broadcast_to(i[:, None], m.shape)[m]
            p1, p2 = (w1 / zb / iz)[m], (w2 / zc / iz)[m]
            if not len(pix):   # nothing in this batch covers a pixel centre
                continue
            order = np.lexsort((z, pix))   # by pixel, nearest first
            pix, z, t, p1, p2 = pix[order], z[order], t[order], p1[order], p2[order]
            first = np.r_[True, pix[1:] != pix[:-1]]
            pix, z, t, p1, p2 = pix[first], z[first], t[first], p1[first], p2[first]
            win = z < zbuf[pix]
            pix = pix[win]
            zbuf[pix], tid[pix], bb1[pix], bb2[pix] = z[win], t[win], p1[win], p2[win]
        s *= 2
    return tid, bb1, bb2


def linear(c):
    c = np.clip(c, 0, 1)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def srgb(c):
    c = np.clip(c, 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def shade(model, tid, b1, b2, light, sun):
    """RGB (0..1) per pixel: bilinear base colour times (1 - light) + light * sun shading by the normal."""
    rgb = np.zeros((len(tid), 3))
    hit = tid >= 0
    t, p1, p2 = tid[hit], b1[hit, None], b2[hit, None]
    tr = model["tris"][t]
    p0 = 1 - p1 - p2
    uv = model["uv"][tr[:, 0]] * p0 + model["uv"][tr[:, 1]] * p1 + model["uv"][tr[:, 2]] * p2
    nor = model["n"][tr[:, 0]] * p0 + model["n"][tr[:, 1]] * p1 + model["n"][tr[:, 2]] * p2
    nor /= np.maximum(np.linalg.norm(nor, axis=1, keepdims=True), 1e-9)
    col = np.ones((len(t), 3))
    for k in np.unique(model["mat"][t]):
        on = model["mat"][t] == k
        f = model["factor"].get(int(k), np.ones(4))[:3]
        if int(k) in model["tex"]:
            img = model["tex"][int(k)]
            th, tw = img.shape[:2]
            u = (uv[on, 0] % 1.0) * tw - 0.5
            v = (uv[on, 1] % 1.0) * th - 0.5
            u0, v0 = np.floor(u).astype(np.int64), np.floor(v).astype(np.int64)
            fu, fv = (u - u0)[:, None], (v - v0)[:, None]
            u0, v0, u1, v1 = u0 % tw, v0 % th, (u0 + 1) % tw, (v0 + 1) % th
            texel = ((img[v0, u0] * (1 - fu) + img[v0, u1] * fu) * (1 - fv) +
                     (img[v1, u0] * (1 - fu) + img[v1, u1] * fu) * fv)
            col[on] = texel if np.all(f == 1) else srgb(linear(texel) * f)   # texture sRGB, factor linear
        else:
            col[on] = srgb(f)   # glTF colour factors are linear; shown as sRGB
    lam = np.abs(nor @ sun)   # double-sided
    rgb[hit] = col * ((1 - light) + light * (0.35 + 0.9 * lam[:, None]))
    return rgb.clip(0, 1)


def overview(model, view, size, box):
    v = model["v"]
    ax = {"top": (0, 2, 1), "front": (0, 1, 2), "side": (2, 1, 0)}[view]
    a, b = v[:, ax[0]], v[:, ax[1]]
    if box:
        a0, b0, a1, b1 = box
    else:
        a0, a1, b0, b1 = a.min(), a.max(), b.min(), b.max()
    k = size / max(a1 - a0, b1 - b0)
    w, h = int((a1 - a0) * k) + 1, int((b1 - b0) * k) + 1
    sx = (a - a0) * k
    sy = (b - b0) * k if view == "top" else (b1 - b) * k   # top: +z down the picture; others: up is up
    depth = v[:, ax[2]]
    sz = (depth.max() - depth + 1) if view == "top" else (depth - depth.min() + 1) if view == "side" else \
        (depth.max() - depth + 1)
    return sx, sy, sz, w, h


def main():
    a = sys.argv[1:]
    if len(a) < 2:
        sys.exit(__doc__ or "usage: glb_render.py <model.glb> <out.png> --view top | --screen N ...")

    def opt(name, n=1, conv=float, default=None):
        if name not in a:
            return default
        i = a.index(name)
        vals = [conv(x) for x in a[i + 1:i + 1 + n]]
        return vals if n > 1 else vals[0]
    model = load(a[0])
    print(f"{len(model['tris'])} triangles; bounds {model['v'].min(0).round(3)} .. {model['v'].max(0).round(3)}")
    cut, boxes = opt("--cut-below"), [[float(x) for x in a[i + 1:i + 5]] for i, s in enumerate(a) if s == "--keep"]
    keep = np.ones(len(model["tris"]), bool)
    if cut is not None:
        keep &= model["v"][model["tris"], 1].max(1) >= cut
    if boxes:   # only triangles whose middle (seen from above) is in one of the boxes
        mid = model["v"][model["tris"]].mean(1)
        keep &= np.any([(mid[:, 0] >= x0) & (mid[:, 0] <= x1) & (mid[:, 2] >= z0) & (mid[:, 2] <= z1)
                        for x0, z0, x1, z1 in boxes], 0)
    model["tris"], model["mat"] = model["tris"][keep], model["mat"][keep]
    ss = int(opt("--ss", default=3))
    sun = np.array([-0.4, 0.8, 0.45])
    sun /= np.linalg.norm(sun)
    if "--view" in a:
        sx, sy, sz, w, h = overview(model, a[a.index("--view") + 1], opt("--size", default=900) * ss,
                                    opt("--box", 4))
        w, h = w - w % ss, h - h % ss
    else:
        n = int(opt("--screen"))
        e = M.map_entries()[n]
        from dw1_disc import iso_files
        files = iso_files(str(M.DISC), by_path=True)
        stem = f"MAP/MAP{n // 15 + 1}/{e['name']}"
        screen, _, (w, h, _), _ = M.decode_map(M.read_file(str(M.DISC), files, stem + ".MAP"),
                                               M.read_file(str(M.DISC), files, stem + ".TFS"))
        r, t, proj, w2, h2 = M.camera_matrix(screen["setup"])
        ax, az = opt("--at", 2)
        yaw = math.radians(opt("--yaw", default=0.0))
        sc, ground = opt("--scale"), opt("--ground", default=0.0)
        m = model["v"]
        # model y up -> DW1 y down; z negated too so the model is not mirrored; then the turn and the place
        p = np.stack([m[:, 0], -(m[:, 1] - ground), -m[:, 2]], 1) * sc
        cy, sy_ = math.cos(yaw), math.sin(yaw)
        world = np.stack([p[:, 0] * cy + p[:, 2] * sy_ + ax, p[:, 1], -p[:, 0] * sy_ + p[:, 2] * cy + az], 1)
        q = world @ np.array(r).T + np.array(t)
        sz = q[:, 2]
        sx = (w2 + proj * q[:, 0] / np.maximum(sz, 1e-6)) * ss
        sy = (h2 + proj * q[:, 1] / np.maximum(sz, 1e-6)) * ss
        w, h = w * ss, h * ss
        model["n"] = np.stack([model["n"][:, 0], model["n"][:, 1], model["n"][:, 2]], 1)
    tid, b1, b2 = rasterize(sx, sy, sz, model["tris"], w, h)
    rgb = shade(model, tid, b1, b2, opt("--light", default=0.35), sun)
    rgba = np.concatenate([rgb, (tid >= 0)[:, None].astype(np.float64)], 1).reshape(h, w, 4)
    if ss > 1:   # box filter down; colour averaged over covered samples only
        rgba = rgba.reshape(h // ss, ss, w // ss, ss, 4)
        cov = rgba[..., 3].mean((1, 3))
        col = (rgba[..., :3] * rgba[..., 3:]).sum((1, 3)) / np.maximum(rgba[..., 3:].sum((1, 3)), 1e-9)
        rgba = np.concatenate([col, cov[..., None]], 2)
    Image.fromarray((rgba * 255 + 0.5).astype(np.uint8), "RGBA").save(a[1])
    print(f"{a[1]}: {rgba.shape[1]} x {rgba.shape[0]}, {int((rgba[..., 3] > 0).sum())} covered pixels")


if __name__ == "__main__":
    main()
