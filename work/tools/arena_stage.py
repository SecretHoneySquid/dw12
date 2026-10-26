# Renders DW1's tournament arena stages (STDDAT T_TOGI: File City's, B_TOGI: Beetleland's, E_TOGI) through any camera, with their own textures as the game puts them in VRAM, for previews and for drawing a tower floor screen in the arena's look.
#   python -P -E work/tools/arena_stage.py preview <T|B|E> <out.png> [--pitch 37] [--dist 9000] [--proj 1000]
# Files come from the disc (STDDAT\<X>_TOGI.TMD / .TIM) into work/out/tower_research/stddat (game art: work/out only).
# The model's objects are drawn as the STD overlay places them (GsInitCoordinate2: all at the origin, std_setup.c
# STD_loadArenaAssets); the TIM file is several TIMs, each uploaded to its own VRAM rect (STD_loadArenaTIMToVRAM).
# Primitives (PS1 TMD layouts): flat / gouraud textured triangles and quads, lit or not (LGT off: their RGB packets),
# texture page and CLUT from each primitive's TSB / CBA, 4- and 8-bit; texel 0x0000 transparent; semi-transparent
# (ABE) primitives blended by their TSB mode (half, add, subtract, quarter add); back faces culled. Lighting: the texel as it is (TGE), lit ones by a plain key light.
import math
import struct
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parents[1]
sys.path.insert(0, str(TOOLS))
import numpy as np  # noqa: E402
import dw1_map as M  # noqa: E402
import dw1_mmd as MM  # noqa: E402
from tim import Tim  # noqa: E402

SRC = ROOT / "work/out/tower_research/stddat"
CULL = 1                       # the sign of the screen-space winding that is a front face
# word layout per (mode & 0xfd = without ABE, LGT off?): (n verts, uv words, colour words, vertex index word offset)
LAYOUT = {
    (0x24, 1): (3, 3, 1, 4), (0x2c, 1): (4, 4, 1, 5), (0x34, 1): (3, 3, 3, 6), (0x3c, 1): (4, 4, 4, 8),
    (0x24, 0): (3, 3, 0, 4), (0x2c, 0): (4, 4, 0, 4), (0x34, 0): (3, 3, 0, 4), (0x3c, 0): (4, 4, 0, 4),
}


def files(name):
    """(TMD bytes, TIM file bytes) of arena X, read from the disc once."""
    tmd, tim = SRC / f"{name}_TOGI.TMD", SRC / f"{name}_TOGI.TIM"
    if not tmd.exists():
        from dw1_disc import iso_files
        fl = iso_files(str(M.DISC), by_path=True)
        SRC.mkdir(parents=True, exist_ok=True)
        for p in (tmd, tim):
            p.write_bytes(M.read_file(str(M.DISC), fl, f"STDDAT/{p.name}"))
    return tmd.read_bytes(), tim.read_bytes()


def vram_of(timfile):
    vram = np.zeros((512, 1024), np.uint16)
    off = 0
    while off < len(timfile):
        try:
            t, off = Tim.parse(timfile, off)
        except Exception:
            break
        x, y, w, h = t.image_rect
        vram[y:y + h, x:x + w] = np.frombuffer(t.image, "<u2").reshape(h, w)
        if t.clut is not None:
            cx, cy, cw, ch = t.clut_rect
            vram[cy:cy + ch, cx:cx + cw] = np.frombuffer(t.clut, "<u2")[:cw * ch].reshape(ch, cw)
    return vram


def rgb15(w):
    w = np.asarray(w, np.int64)
    r, g, b = w & 31, (w >> 5) & 31, (w >> 10) & 31
    return np.stack([(r << 3) | (r >> 2), (g << 3) | (g >> 2), (b << 3) | (b >> 2)], -1).astype(np.float64)


def prims(tmd_bytes):
    """[(world verts (n, 3) DW1 y down, uvs (n, 2), tsb, cba, semi, lit)] of every object, at the origin."""
    t = MM.Tmd.parse(tmd_bytes)
    V = np.frombuffer(t.vpool, "<i2").reshape(-1, 4)[:, :3].astype(np.float64)
    out = []
    for o in t.objects:
        vo = V[o["v_index"]:o["v_index"] + o["nv"]]
        blob, p = o["prims"], 0
        while p < len(blob):
            olen, ilen, flag, mode = blob[p:p + 4]
            body = blob[p + 4:p + 4 + ilen * 4]
            p += 4 + ilen * 4
            lay = LAYOUT.get((mode & 0x3c, flag & 1))
            if not (mode & 4) or lay is None:
                continue
            n, nuv, ncol, vofs = lay
            words = struct.unpack_from(f"<{ilen}I", body)
            uvs = [(words[i] & 0xff, (words[i] >> 8) & 0xff) for i in range(n)]
            cba, tsb = words[0] >> 16, words[1] >> 16
            if flag & 1:
                idx = []
                for k in range(n):
                    w = words[vofs + k // 2]
                    idx.append(w & 0xffff if k % 2 == 0 else w >> 16)
            else:   # lit: normal / vertex pairs (flat: n0 v0, v1 v2, v3; gouraud: n0 v0, n1 v1, ...)
                if mode & 0x10:
                    idx = [words[vofs + k] >> 16 for k in range(n)]
                else:
                    idx = [words[vofs] >> 16] + [
                        (words[vofs + 1 + (k - 1) // 2] >> (0 if (k - 1) % 2 == 0 else 16)) & 0xffff for k in range(1, n)]
            out.append((vo[idx], np.array(uvs, np.float64), tsb, cba, bool(mode & 2), not (flag & 1) and not (mode & 1)))
    return out


def texel(vram, tsb, cba, u, v):
    """RGB (n, 3) and opaque (n,) of texels u, v (ints) in a page / CLUT."""
    tx, ty, tp = (tsb & 0xf) * 64, ((tsb >> 4) & 1) * 256, (tsb >> 7) & 3
    cx, cy = (cba & 0x3f) * 16, cba >> 6
    u, v = np.clip(u, 0, 255), np.clip(v, 0, 255)
    if tp == 0:
        w = vram[ty + v, tx + u // 4]
        i = (w >> ((u & 3) * 4)) & 0xf
        c = vram[cy, cx + i]
    elif tp == 1:
        w = vram[ty + v, tx + u // 2]
        i = (w >> ((u & 1) * 8)) & 0xff
        c = vram[cy, np.clip(cx + i, 0, 1023)]
    else:
        c = vram[ty + v, tx + u]
    return rgb15(c), c != 0


def render(name, setup, ss=3, light=(0.4, -0.8, -0.45)):
    """The arena through a dw1_map setup (camera_matrix): (rgb H x W x 3 float at 1x, depth H x W at 1x)."""
    tmd, tim = files(name)
    vram = vram_of(tim)
    rot, tr, h, w2, h2 = M.camera_matrix(setup)
    rot, tr = np.array(rot), np.array(tr)
    W, H = setup["width"] * M.TILE * ss, setup["height"] * M.TILE * ss
    img = np.zeros((H, W, 3))
    zb = np.full((H, W), np.inf)
    L = np.array(light) / np.linalg.norm(light)
    later = []
    for P, uv, tsb, cba, semi, lit in prims(tmd):
        tris = [(0, 1, 2), (1, 3, 2)] if len(P) == 4 else [(0, 1, 2)]
        shade = 1.0
        if lit:
            nrm = np.cross(P[1] - P[0], P[2] - P[0])
            nrm /= max(np.linalg.norm(nrm), 1e-9)
            shade = 0.55 + 0.45 * abs(nrm @ L)
        for o in tris:
            (later if semi else []).append((P, uv, tsb, cba, o, shade))
            if semi:
                continue
            _raster(P, uv, tsb, cba, o, shade, rot, tr, h, w2, h2, ss, W, H, vram, img, zb, False)
    for P, uv, tsb, cba, o, shade in later:
        _raster(P, uv, tsb, cba, o, shade, rot, tr, h, w2, h2, ss, W, H, vram, img, zb, True)
    img = img.reshape(H // ss, ss, W // ss, ss, 3).mean((1, 3))
    zz = np.where(np.isfinite(zb), zb, 1e9).reshape(H // ss, ss, W // ss, ss).min((1, 3))
    return img, zz


def _raster(P, uv, tsb, cba, o, shade, rot, tr, h, w2, h2, ss, W, H, vram, img, zb, semi):
    q = P[list(o)] @ rot.T + tr
    if (q[:, 2] <= 1).any():
        return
    xs, ys, zs = (w2 + h * q[:, 0] / q[:, 2]) * ss, (h2 + h * q[:, 1] / q[:, 2]) * ss, q[:, 2]
    x0, x1 = max(int(xs.min()), 0), min(int(xs.max()) + 1, W)
    y0, y1 = max(int(ys.min()), 0), min(int(ys.max()) + 1, H)
    if x0 >= x1 or y0 >= y1:
        return
    det = (xs[1] - xs[0]) * (ys[2] - ys[0]) - (xs[2] - xs[0]) * (ys[1] - ys[0])
    if abs(det) < 1e-9 or det * CULL < 0:   # back faces are not drawn (GsSortObject4: no FCE flag here)
        return
    gx, gy = np.meshgrid(np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
    l1 = ((gx - xs[0]) * (ys[2] - ys[0]) - (xs[2] - xs[0]) * (gy - ys[0])) / det
    l2 = ((xs[1] - xs[0]) * (gy - ys[0]) - (gx - xs[0]) * (ys[1] - ys[0])) / det
    l0 = 1 - l1 - l2
    inside = (l0 >= -1e-6) & (l1 >= -1e-6) & (l2 >= -1e-6)
    if not inside.any():
        return
    iz = l0 / zs[0] + l1 / zs[1] + l2 / zs[2]
    t = uv[list(o)]
    u = (l0 * t[0, 0] / zs[0] + l1 * t[1, 0] / zs[1] + l2 * t[2, 0] / zs[2]) / iz
    v = (l0 * t[0, 1] / zs[0] + l1 * t[1, 1] / zs[1] + l2 * t[2, 1] / zs[2]) / iz
    yy, xx = gy[inside].astype(int), gx[inside].astype(int)
    zz = (1 / iz)[inside]
    col, op = texel(vram, tsb, cba, u[inside].astype(int), v[inside].astype(int))
    keep = op & (zz < zb[yy, xx] + (0 if not semi else 1e-3))
    if semi:   # the TSB's blend mode: 0 half and half, 1 add, 2 subtract, 3 add a quarter
        abr = (tsb >> 5) & 3
        bgc, fg = img[yy[keep], xx[keep]], col[keep] * shade
        img[yy[keep], xx[keep]] = (bgc * 0.5 + fg * 0.5 if abr == 0 else np.minimum(bgc + fg, 255) if abr == 1
                                   else np.maximum(bgc - fg, 0) if abr == 2 else np.minimum(bgc + fg * 0.25, 255))
    else:
        zb[yy[keep], xx[keep]] = zz[keep]
        img[yy[keep], xx[keep]] = col[keep] * shade


def field_setup(pitch=37.0, dist=9000.0, proj=1000, width=5, height=4, look_z=0.0):
    """A DW1 field camera (yaw 0) looking down at the arena's centre."""
    a = math.radians(pitch)
    ey, ez = -dist * math.sin(a), -dist * math.cos(a) + look_z
    vals = [0, round(ey / 2) * 2, round(ez / 2) * 2, 0, 0, round(look_z / 2) * 2]
    return {"view": dict(zip(M.SETUP_WORDS, [x // 2 for x in vals])), "projection": proj, "width": width,
            "height": height}


def main():
    a = sys.argv[1:]
    if a[:1] != ["preview"] or len(a) < 3:
        sys.exit(open(__file__).readlines()[1])

    def opt(k, d):
        return float(a[a.index(k) + 1]) if k in a else d
    setup = field_setup(opt("--pitch", 37.0), opt("--dist", 9000.0), int(opt("--proj", 1000)))
    img, _ = render(a[1], setup)
    from PIL import Image
    Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).save(a[2])
    print(f"{a[1]}_TOGI -> {a[2]}")


if __name__ == "__main__":
    main()
