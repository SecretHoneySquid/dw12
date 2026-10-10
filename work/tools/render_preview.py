# Render an OBJ (+MTL with PNG textures written by our tools) to a 3-view PNG (front, side, 3/4) with a z-buffer; stdlib only.
import math
import struct
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import tim as T  # noqa: E402

SIZE = 300


def read_png(path):
    """Minimal reader for our own 8-bit RGB PNGs (any filter type)."""
    b = Path(path).read_bytes()
    p, w, h, data = 8, 0, 0, b""
    while p < len(b):
        ln, kind = struct.unpack_from(">I4s", b, p)
        body = b[p + 8:p + 8 + ln]
        if kind == b"IHDR":
            w, h = struct.unpack_from(">II", body)
        elif kind == b"IDAT":
            data += body
        p += 12 + ln
    raw, stride, rows, prev = zlib.decompress(data), w * 3, [], bytearray(w * 3)
    for y in range(h):
        f, line = raw[y * (stride + 1)], bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride):
            a = line[i - 3] if i >= 3 else 0
            c = prev[i - 3] if i >= 3 else 0
            pred = (0, a, prev[i], (a + prev[i]) // 2,
                    a if abs(prev[i] - c) <= abs(a - c) and abs(prev[i] - c) <= abs(a + prev[i] - 2 * c)
                    else prev[i] if abs(a - c) <= abs(a + prev[i] - 2 * c) else c)[f] if f else 0
            line[i] = (line[i] + pred) & 255
        rows.append([tuple(line[x * 3:x * 3 + 3]) for x in range(w)])
        prev = line
    return w, h, rows


def load_obj(path):
    path = Path(path)
    vs, vts, faces, tex, cur = [], [], [], {}, None
    for line in path.read_text().splitlines():
        p = line.split()
        if not p:
            continue
        if p[0] == "mtllib":
            name = None
            for m in (path.parent / p[1]).read_text().splitlines():
                q = m.split()
                if q and q[0] == "newmtl":
                    name = q[1]
                elif q and q[0] == "map_Kd":
                    tex[name] = read_png(path.parent / q[1])
        elif p[0] == "v":
            vs.append(tuple(map(float, p[1:4])))
        elif p[0] == "vt":
            vts.append(tuple(map(float, p[1:3])))
        elif p[0] == "usemtl":
            cur = p[1]
        elif p[0] == "f":
            idx = [tuple(int(x) - 1 for x in c.split("/")[:2]) for c in p[1:]]
            for k in range(1, len(idx) - 1):  # fan-triangulate
                faces.append((cur, idx[0], idx[k], idx[k + 1]))
    return vs, vts, faces, tex


def render_view(vs, vts, faces, tex, yaw):
    c, s = math.cos(yaw), math.sin(yaw)
    pts = [(x * c + z * s, y, -x * s + z * c) for x, y, z in vs]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    span = max(max(xs) - min(xs), max(ys) - min(ys)) or 1
    k = (SIZE - 20) / span
    cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    scr = [((x - cx) * k + SIZE / 2, (cy - y) * k + SIZE / 2, z) for x, y, z in pts]
    img = [[(60, 60, 70)] * SIZE for _ in range(SIZE)]
    zb = [[-1e30] * SIZE for _ in range(SIZE)]
    for mat, *corner in faces:
        (x0, y0, z0), (x1, y1, z1), (x2, y2, z2) = (scr[i[0]] for i in corner)
        area = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
        if abs(area) < 1e-9:
            continue
        uv = [vts[i[1]] for i in corner]
        tw, th, trows = tex.get(mat, (1, 1, [[(255, 0, 255)]]))
        for py in range(max(0, int(min(y0, y1, y2))), min(SIZE, int(max(y0, y1, y2)) + 1)):
            for px in range(max(0, int(min(x0, x1, x2))), min(SIZE, int(max(x0, x1, x2)) + 1)):
                fx, fy = px + 0.5, py + 0.5
                w0 = ((x1 - fx) * (y2 - fy) - (x2 - fx) * (y1 - fy)) / area
                w1 = ((x2 - fx) * (y0 - fy) - (x0 - fx) * (y2 - fy)) / area
                w2 = 1 - w0 - w1
                if min(w0, w1, w2) < -1e-6:
                    continue
                z = w0 * z0 + w1 * z1 + w2 * z2
                if z <= zb[py][px]:
                    continue
                zb[py][px] = z
                u = w0 * uv[0][0] + w1 * uv[1][0] + w2 * uv[2][0]
                v = w0 * uv[0][1] + w1 * uv[1][1] + w2 * uv[2][1]
                img[py][px] = trows[min(th - 1, max(0, int((1 - v) * th)))][min(tw - 1, max(0, int(u * tw)))]
    return img


def main():
    if len(sys.argv) != 3:
        sys.exit("usage: python render_preview.py <model.obj> <out.png>")
    vs, vts, faces, tex = load_obj(sys.argv[1])
    # OBJ is Y-up with the model facing -Z (PS1 +Z flipped); views: front, side, 3/4.
    views = [render_view(vs, vts, faces, tex, a) for a in (0.0, math.pi / 2, math.pi * 3 / 4)]
    rows = [sum((v[y] for v in views), []) for y in range(SIZE)]
    T.write_png(sys.argv[2], SIZE * 3, SIZE, rows)
    print(f"{len(faces)} triangles -> {sys.argv[2]}")


if __name__ == "__main__":
    main()
