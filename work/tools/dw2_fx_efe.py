# Build one new DW1 tech effect block (EFEDAT format, 0x5000 bytes) from a DW2 skill's effect models: TMD + repacked TIM, baked bone tables and a generated EFE script (controller, carriers, hit).
#   python dw2_fx_efe.py <dw2 extracted dir> <dw1 decomp root> <new_techs.json> <tech id> <out.efe> [--no-limit]
# Script VM and block layout: dw1 src/btl/battle_effect.c (see efe_disasm.py and NOTES section 18).
import json
import math
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw2_model as D  # noqa: E402
import efe_disasm as E  # noqa: E402
import tim as T  # noqa: E402

BLOCK = 0x5000
SCALE = 5.11            # DW2 units per DW1 unit
RATE = 1.5              # DW2 effect frames per DW1 battle tick (DW2 ~30 fps, DW1 battles 20 fps; inferred)
TEX_W, TEX_H = 256, 32  # one EFE texture slot: 64 halfwords x 32 rows at 4bpp
MAX_PALETTES = 6        # CLUT rows per EFE slot (BTL_setupLoadedEFEFile)
CBA_BASE = 0x7A08       # TMD CLUT value of slot 0, row 0; the loader adds the slot's offset
INST_STRIDE = 0x44      # frame, pos/rot (0x04), offset vector (0x1C), scale (0x28), table base (0x34), length (0x38),
                        # TMD object (0x3C), table index (0x40)
CONTEXT_SIZE = 28       # EfeSubEffect
UVANIM_SIZE = 32        # EfeUvAnim (zeroed by the loader for every TMD object)
FX_KEYS = {"cast0": 0, "cast1": 1, "cast2": 2, "hit0": 6, "hit1": 7, "hit2": 8}


# ---------------------------------------------------------------- assembler


class Asm:
    """EFE script + data in one address space (offsets from block + 0x34); labels resolved at link time."""

    def __init__(self, subs):
        self.code, self.labels, self.fix = bytearray(), {}, []
        self.sub_ids = {name: n for n, name in subs.items()}
        self.data, self.dlabels = [], {}

    def label(self, name):
        self.labels[name] = len(self.code)

    def _w(self, *words):
        for w in words:
            if isinstance(w, str):
                self.fix.append((len(self.code), w))
                w = 0
            self.code += struct.pack("<h", w if w < 0x8000 else w - 0x10000)

    @staticmethod
    def _var(v):
        seg, off = v                      # ("l", off): current instance; ("g", off or label): block data
        return off, 0 if seg == "l" else 1

    def ld_imm(self, v):
        self._w(0x00, v, 0)

    def ld(self, v):
        self._w(0x401, *self._var(v))

    def ld_idx(self, table, idx):
        off, seg = self._var(idx)        # s16 table entry (0x200) indexed by an s32 variable (0x4000)
        self._w(0x4203, table, 0, off, seg)

    def op(self, oper, v):
        self._w(0x404 | ("set", "add", "sub", "mul", "div", "mod", "shl", "shr").index(oper) << 12, *self._var(v))

    def br(self, cmp, v, target):
        self._w(0x407 | ("eq", "ne", "lt", "le", "gt", "ge").index(cmp) << 12, *self._var(v), target, 0)

    def jmp(self, target):
        self._w(0x09, target)

    def push_imm(self, v):
        self._w(0x0A, v, 0)

    def push_var(self, v):
        self._w(0x40B, *self._var(v))

    def push_addr(self, v):
        self._w(0x0C, *self._var(v))

    def call(self, target):
        self._w(0x0D, target, 0)

    def sub(self, name):
        self._w(0x0E | self.sub_ids[name] << 8)

    def ret(self):
        self._w(0x0F)

    def spawn(self, n, inst, stride):
        self._w(0x11, n, inst, -9555, stride, 0)

    def set_imm(self, v, value):
        self.ld_imm(value)
        self.op("set", v)

    def dat(self, name, blob, align=4):
        self.data.append((name, bytes(blob), align))

    def link(self):
        """Returns (code+data bytes, label map). Data follows the code."""
        out = bytearray(self.code)
        for name, blob, align in self.data:
            out += bytes(-len(out) % align)
            self.labels[name] = len(out)
            out += blob
        for pos, name in self.fix:
            struct.pack_into("<h", out, pos, self.labels[name])
        if len(out) >= 0x8000:
            raise SystemExit("script/data area over 32 KB (offsets are int16)")
        return out, self.labels


# ---------------------------------------------------------------- DW2 effect parts


def yxz(r):
    """Euler angles (4096 = 360 deg) for RotMatrixYXZ, R = Ry * Rx * Rz (inverse of DW1 matrixToEuler2)."""
    rx = math.asin(max(-1.0, min(1.0, -r[1][2])))
    if abs(r[1][2]) > 0.9999:
        ry, rz = math.atan2(-r[2][0], r[0][0]), 0.0
    else:
        ry, rz = math.atan2(r[0][2], r[2][2]), math.atan2(r[1][0], r[1][1])
    return [int(round(v * 2048 / math.pi)) for v in (rx, ry, rz)]


def s16(v):
    return max(-32768, min(32767, int(round(v))))


class Part:
    """One DW2 effect model + its 60-frame bone animation, baked per bone to DW1 ticks. Polygons are grouped by
    texture animation: None = static, else (entry id, CLUT, image moves) = one flipbook played by a UV animation."""

    def __init__(self, xdir, model_id, anim_id, spec):
        rd = lambda i: (Path(xdir) / f"{i:03X}.bin").read_bytes()  # noqa: E731
        self.spec, self.model = spec, D.Model(rd(model_id))
        anim = D.AnimFile(rd(anim_id), self.model.n)
        frames = anim.frames(0)
        self.texanim = parse_texanim(self.model)
        world = [D.world_matrices(self.model, anim, k) for k in frames]
        travel = spec.get("strip_travel")   # bone whose translation is removed (the carrier moves instead)
        self.rate = RATE * spec.get("speed", 1.0)      # DW2 frames per DW1 tick
        self.size = spec.get("size", 1.0)              # extra scale on the whole part
        # skip: DW2 frames left out at the start (Terra Force's thrown ball starts formed, not gathering again);
        # ticks: at most this many DW1 ticks (the ball gathering over his head ends when he throws it)
        self.skip = spec.get("skip", 0)
        self.ticks = max(1, int((len(frames) - self.skip) / self.rate))
        self.ticks = min(self.ticks, spec.get("ticks", self.ticks))
        self.tracks = []
        keep = spec.get("bones")                       # optional subset of the model's bones (block size)
        for b, bone in enumerate(self.model.bones):
            if not bone["quads"] and not bone["tris"] or (keep is not None and b not in keep):
                continue
            series = []
            for t in range(self.ticks):
                f = min(len(frames) - 1, int(round(self.skip + t * self.rate)))
                r, p = world[f][b]
                if travel is not None:
                    p = [a - c + c0 for a, c, c0 in zip(p, world[f][travel][1], world[0][travel][1])]
                sc = [math.sqrt(sum(r[i][j] ** 2 for i in range(3))) for j in range(3)]
                if min(sc) < 0.02:
                    series.append(None)                     # hidden (DW2 flipbook bones scale to 0)
                    continue
                rn = [[r[i][j] / sc[j] for j in range(3)] for i in range(3)]
                series.append([s16(c / SCALE * self.size) for c in p] + yxz(rn) + [s16(s * 4096) for s in sc])
            vis = [t for t, v in enumerate(series) if v is not None]
            if not vis:
                continue
            a, z = vis[0], vis[-1]
            rows = [v if v is not None else [0, 0, 0, 0, 0, 0, 0, 0, 0] for v in series[a:z + 1]]
            groups = []
            for p in bone["quads"] + bone["tris"]:
                g = self.poly_group(p)
                if g not in groups:
                    groups.append(g)
            self.tracks.append({"bone": b, "start": a, "rows": rows, "groups": groups})
        # leading ticks where nothing is visible become a spawn delay (a projectile must not fly unseen)
        self.delay = min([t["start"] for t in self.tracks] or [0])
        for t in self.tracks:
            t["start"] -= self.delay
        self.ticks -= self.delay

    @staticmethod
    def poly_entry_use(p, e):
        """(image moves, palette moves) for polygon p under texture animation entry e."""
        us, vs = [u for u, _ in p["uv"]], [v for _, v in p["uv"]]
        x0, y0, x1, y1 = e["dst"]
        return (x0 <= min(us) and max(us) <= x1 and y0 <= min(vs) and max(vs) <= y1), p["clut"] == e["clut"]

    def poly_group(self, p):
        """None for a static polygon, else (entry id, CLUT, image moves) of the first entry that animates it."""
        for e in self.texanim:
            img, pal = self.poly_entry_use(p, e)
            if img or pal:
                return (e["id"], p["clut"], img)
        return None

    def state_at(self, t):
        """{entry id: flipbook frame} at DW1 tick t of the part (DW2's timer starts when the model is attached)."""
        f = int(round(self.skip + (t + self.delay) * self.rate))
        return {e["id"]: (f // e["step"]) % len(e["frames"]) for e in self.texanim}

    def poly_source(self, p, state):
        """Polygon p's (CLUT, UVs) with the texture animation frames in `state` ({entry id: frame}) applied."""
        g = self.poly_group(p)
        if g is None or g[0] not in state:
            return p["clut"], p["uv"]
        e = self.texanim[g[0]]
        sx, sy, cx, cy = e["frames"][state[g[0]]]
        uv = p["uv"]
        if g[2]:
            uv = [(u + sx - e["dst"][0], v + sy - e["dst"][1]) for u, v in uv]
        return ((cy << 6) | (cx >> 4)) if p["clut"] == e["clut"] else p["clut"], uv


def parse_texanim(model):
    """Gfx_AnimateModelTex data after the bone depth list (games/dw2 src/main/anim.c): up to 10 fixed 10-byte
    parts (none in the effect models), then after a 0xFE marker 0x2A-byte entries, each copying one image rect
    (dst x/w in halfwords = 4 texels) and one CLUT row per frame; frames advance every 2 timer units, `period`
    units per cycle. Returns [{id, dst (texel box), clut (dst CLUT value), frames [(sx, sy, cx, cy) texels/hw],
    step}]; `step` = DW2 animation frames per flipbook frame (timer += 2 per frame at 30 fps)."""
    b, p, out = model.raw, model.texanim_off, []
    for i in range(10):
        if i >= 2 and b[p] in (0xFF, 0xFE):
            break
        if b[p] != 0xFF:
            raise SystemExit("fixed texture animation parts are not supported (none in DW2 effect models)")
        p += 10
    if b[p] != 0xFE:
        return out
    q = p + 1
    for k in range(10):
        e = b[q:q + 0x2A]
        if e[0] == 0xFF:
            break
        dx, dy, w, h, dx2, dy2, w2, h2, period = e[:9]
        n = max(1, period // 2)
        uv = e[10:10 + 4 * n]
        out.append({"id": k, "dst": (dx * 4, dy, (dx + w) * 4 - 1, dy + h - 1), "clut": (dy2 << 6) | (dx2 >> 4),
                    "frames": [(uv[4 * f] * 4, uv[4 * f + 1], uv[4 * f + 2], uv[4 * f + 3]) for f in range(n)],
                    "step": 1})
        q += 0x2A
    return out


# ---------------------------------------------------------------- texture


def palette_words(model, clut):
    row, x = clut >> 6, (clut & 0x3F) * 16
    w = model.tim.image_rect[2]
    return list(struct.unpack_from("<16H", model.tim.image, row * w * 2 + x * 2))


def rgb(c):
    return ((c & 31) << 3, ((c >> 5) & 31) << 3, ((c >> 10) & 31) << 3)


def to_word(r, g, b, stp):
    v = (min(31, r >> 3)) | (min(31, g >> 3) << 5) | (min(31, b >> 3) << 10) | (stp << 15)
    return v or (0x8000 if not stp else v)   # never produce 0x0000 (transparent) from a visible colour


def color_dist(a, b):
    ca, cb = rgb(a), rgb(b)
    return sum((x - y) ** 2 for x, y in zip(ca, cb)) + (0 if (a >> 15) == (b >> 15) else 10 ** 6)


def merge_boxes(groups):
    """Merge touching boxes of the same key in place: [{key, box, polys}]."""
    merged = True
    while merged:
        merged = False
        i = 0
        while i < len(groups):
            a = groups[i]
            i += 1
            for j in range(len(groups) - 1, i - 1, -1):
                c = groups[j]
                if a["key"] == c["key"] and not (a["box"][2] + 1 < c["box"][0] or c["box"][2] + 1 < a["box"][0] or
                                                 a["box"][3] + 1 < c["box"][1] or c["box"][3] + 1 < a["box"][1]):
                    a["box"] = [min(a["box"][0], c["box"][0]), min(a["box"][1], c["box"][1]),
                                max(a["box"][2], c["box"][2]), max(a["box"][3], c["box"][3])]
                    a["polys"] += c["polys"]
                    del groups[j]
                    merged = True
    return groups


def prepare_texture(parts):
    """Texture units (done once): a static island (merged UV boxes per part + CLUT) or a flipbook (one island per
    frame, same box, colours resolved per frame) per part + animation group. Units are grouped by source
    palettes and merged down to MAX_PALETTES; all frames of a flipbook share one CLUT row (a UV animation cannot
    change it)."""
    units = []
    for pi, part in enumerate(parts):
        m = part.model
        idx, sw = m.tim.indices(), m.tim.width_px
        found = []
        polys = [(tr["bone"], k, p) for tr in part.tracks
                 for k, p in enumerate(m.bones[tr["bone"]]["quads"] + m.bones[tr["bone"]]["tris"])]
        clut_of = {}
        if part.spec.get("merge_cluts"):     # static polygons share the part's most used CLUT (texture stored once)
            cs = [p["clut"] for _, _, p in polys if part.poly_group(p) is None]
            main = max(set(cs), key=cs.count) if cs else None
            clut_of = {(b, k): main for b, k, p in polys if part.poly_group(p) is None}
        for b, k, p in polys:
            g = part.poly_group(p)
            us, vs = [u for u, _ in p["uv"]], [v for _, v in p["uv"]]
            found.append({"key": (g, clut_of.get((b, k), p["clut"])), "box": [min(us), min(vs), max(us), max(vs)],
                          "polys": [(b, k)]})
        # static polygons: touching boxes merged; a flipbook: one union box (one UV animation moves all of it)
        flip = {}
        for f in found:
            if f["key"][0] is None:
                continue
            u = flip.setdefault(f["key"], {"key": f["key"], "box": list(f["box"]), "polys": []})
            u["box"] = [min(u["box"][0], f["box"][0]), min(u["box"][1], f["box"][1]),
                        max(u["box"][2], f["box"][2]), max(u["box"][3], f["box"][3])]
            u["polys"] += f["polys"]
        for grp in merge_boxes([f for f in found if f["key"][0] is None]) + list(flip.values()):
            g, clut = grp["key"]
            u0, v0, u1, v1 = grp["box"]
            frames = [None] if g is None else range(len(part.texanim[g[0]]["frames"]))
            isls = []
            for f in frames:
                du = dv = 0
                c = clut
                if g is not None:
                    e = part.texanim[g[0]]
                    sx, sy, cx, cy = e["frames"][f]
                    if g[2]:
                        du, dv = sx - e["dst"][0], sy - e["dst"][1]
                    if clut == e["clut"]:
                        c = (cy << 6) | (cx >> 4)
                pal = palette_words(m, c)
                px = [[pal[idx[(v0 + dv + y) * sw + u0 + du + x]] for x in range(u1 - u0 + 1)]
                      for y in range(v1 - v0 + 1)]
                isls.append({"pixels": px, "pal": pal})
            rot = v1 - v0 > u1 - u0              # tall islands are stored turned 90 degrees (the slot is 256x32)
            if rot:
                for f in isls:
                    f["pixels"] = [list(col) for col in zip(*f["pixels"])]
            units.append({"part": pi, "model": m, "group": g, "box": grp["box"], "polys": grp["polys"],
                          "frames": isls, "rot": rot})
    by_pal = {}
    for u in units:
        grp = by_pal.setdefault(tuple(w for f in u["frames"] for w in f["pal"]), {"units": [], "colors": {}})
        grp["units"].append(u)
        for f in u["frames"]:
            for row in f["pixels"]:
                for c in row:
                    if c:
                        grp["colors"][c] = grp["colors"].get(c, 0) + 1
    groups = list(by_pal.values())

    def gdist(a, b):
        return sum(n * min(color_dist(c, d) for d in b["colors"]) for c, n in a["colors"].items()) if b["colors"] else 0

    while len(groups) > MAX_PALETTES:
        _, i, j = min((gdist(groups[i], groups[j]) + gdist(groups[j], groups[i]), i, j)
                      for i in range(len(groups)) for j in range(i + 1, len(groups)))
        for c, n in groups[j]["colors"].items():
            groups[i]["colors"][c] = groups[i]["colors"].get(c, 0) + n
        groups[i]["units"] += groups[j]["units"]
        del groups[j]
    for k, grp in enumerate(groups):
        for u in grp["units"]:
            u["row"] = k
    return units, groups


def resample(pixels, scale):
    """Box filter over visible texels; a texel is transparent if most of its block is."""
    h, w = len(pixels), len(pixels[0])
    dw, dh = max(1, math.ceil(w * scale)), max(1, math.ceil(h * scale))
    out = []
    for y in range(dh):
        row = []
        ys = range(int(y * h / dh), max(int(y * h / dh) + 1, int((y + 1) * h / dh)))
        for x in range(dw):
            xs = range(int(x * w / dw), max(int(x * w / dw) + 1, int((x + 1) * w / dw)))
            vis = [c for c in (pixels[yy][xx] for yy in ys for xx in xs) if c]
            if len(vis) * 2 < len(ys) * len(xs):
                row.append(0)
                continue
            stp = 1 if sum(c >> 15 for c in vis) * 2 >= len(vis) else 0
            cols = [rgb(c) for c in vis]
            row.append(to_word(*[sum(c[i] for c in cols) // len(cols) for i in range(3)], stp))
        out.append(row)
    return out


def build_texture(prepared, scale):
    """Resample by `scale`, quantize each palette group to 15 colours + transparent, shelf-pack into 256x32 (a
    flipbook's frames consecutively). Returns (tim, uvmap {(part, bone, poly): (CLUT row, UVs of frame 0)},
    flips {(part, bone, poly): [(u, v) frame origins]}) or None if it does not fit."""
    units, groups = prepared
    for u in units:
        for f in u["frames"]:
            f["small"] = resample(f["pixels"], scale)
        u["dw"], u["dh"] = len(u["frames"][0]["small"][0]), len(u["frames"][0]["small"])
    x = y = shelf = 0
    for u in sorted(units, key=lambda u: (-u["dh"], -u["dw"] * len(u["frames"]))):
        u["at"] = []
        for _ in u["frames"]:
            if x + u["dw"] > TEX_W:
                x, y, shelf = 0, y + shelf + 1, 0
            if u["dw"] > TEX_W or y + u["dh"] > TEX_H:
                return None
            u["at"].append((x, y))
            x += u["dw"] + 1
            shelf = max(shelf, u["dh"])
    clut = bytearray()
    for grp in groups:
        colors = {}
        for u in grp["units"]:
            for f in u["frames"]:
                for row in f["small"]:
                    for c in row:
                        if c:
                            colors[c] = colors.get(c, 0) + 1
        pal = quantize(colors, 15)
        clut += struct.pack("<16H", *([0] + pal + [pal[-1] if pal else 0x8000] * (15 - len(pal))))
        nearest = {c: 1 + min(range(len(pal)), key=lambda i: color_dist(c, pal[i])) for c in colors}
        for u in grp["units"]:
            for f in u["frames"]:
                f["idx"] = [[nearest[c] if c else 0 for c in row] for row in f["small"]]
    pix = bytearray(TEX_W * TEX_H)
    uvmap, flips = {}, {}
    for u in units:
        for f, (ax, ay) in zip(u["frames"], u["at"]):
            for yy, row in enumerate(f["idx"]):
                pix[(ay + yy) * TEX_W + ax:(ay + yy) * TEX_W + ax + len(row)] = bytes(row)
        ax, ay = u["at"][0]
        u0, v0, u1, v1 = u["box"]
        m = u["model"]
        for b, k in u["polys"]:
            p = (m.bones[b]["quads"] + m.bones[b]["tris"])[k]
            if u["rot"]:                   # transposed island: source v runs along the atlas u
                uv = [(ax + (round((pv - v0) * (u["dw"] - 1) / (v1 - v0)) if v1 > v0 else 0),
                       ay + (round((pu - u0) * (u["dh"] - 1) / (u1 - u0)) if u1 > u0 else 0)) for pu, pv in p["uv"]]
            else:
                uv = [(ax + (round((pu - u0) * (u["dw"] - 1) / (u1 - u0)) if u1 > u0 else 0),
                       ay + (round((pv - v0) * (u["dh"] - 1) / (v1 - v0)) if v1 > v0 else 0)) for pu, pv in p["uv"]]
            uvmap[(u["part"], b, k)] = (u["row"], uv)
            if u["group"] is not None:
                flips[(u["part"], b, k)] = u["at"]
    image = bytes(pix[i] | (pix[i + 1] << 4) for i in range(0, len(pix), 2))
    return T.Tim(0, (576, 256, TEX_W // 4, TEX_H), image, (128, 488, 16, len(groups)), bytes(clut)), uvmap, flips


def quantize(colors, n):
    """Median cut over 15-bit colours (weighted), never mixing STP states; returns <= n words."""
    boxes = [[(c, w) for c, w in colors.items() if (c >> 15) == s] for s in (0, 1)]
    boxes = [b for b in boxes if b]
    while len(boxes) < n:
        cand = [(max(max(rgb(c)[i] for c, _ in b) - min(rgb(c)[i] for c, _ in b) for i in range(3)), k)
                for k, b in enumerate(boxes) if len(b) > 1]
        if not cand:
            break
        _, k = max(cand)
        b = boxes.pop(k)
        ch = max(range(3), key=lambda i: max(rgb(c)[i] for c, _ in b) - min(rgb(c)[i] for c, _ in b))
        b.sort(key=lambda cw: rgb(cw[0])[ch])
        total, acc, cut = sum(w for _, w in b), 0, 1
        for i, (_, w) in enumerate(b):
            acc += w
            if acc * 2 >= total:
                cut = max(1, min(len(b) - 1, i + 1))
                break
        boxes += [b[:cut], b[cut:]]
    out = []
    for b in boxes:
        tw = sum(w for _, w in b)
        avg = [sum(rgb(c)[i] * w for c, w in b) // tw for i in range(3)]
        out.append(to_word(*avg, b[0][0] >> 15))
    return out


# ---------------------------------------------------------------- TMD


def encode_prims(polys, uvs):
    """Unlit flat textured prims (raw texture), semi-transparent where DW2's are; uvs[k] = (CLUT row, UVs)."""
    out = bytearray()
    for p, (row, uv) in zip(polys, uvs):
        cba, tsb = CBA_BASE + 64 * row, p["tpage"] & 0x60
        if len(p["v"]) == 4:
            out += bytes((9, 7, 1, 0x2F if p["semi"] else 0x2D))
            out += struct.pack("<BBH BBH BBH BBH", uv[0][0], uv[0][1], cba, uv[1][0], uv[1][1], tsb,
                               uv[2][0], uv[2][1], 0, uv[3][0], uv[3][1], 0)
            out += bytes((128, 128, 128, 0)) + struct.pack("<4H", *p["v"])
        else:
            out += bytes((7, 6, 1, 0x27 if p["semi"] else 0x25))
            out += struct.pack("<BBH BBH BBH", uv[0][0], uv[0][1], cba, uv[1][0], uv[1][1], tsb, uv[2][0], uv[2][1], 0)
            out += bytes((128, 128, 128, 0)) + struct.pack("<3H", *p["v"]) + bytes(2)
    return bytes(out)


def uv_keyframes(origins, ticks_per_frame=1):
    """EfeUvKeyframe list for a flipbook (BTL_tickEFEUVAnimation): entering keyframe k shifts the object's UVs by
    origin[k] - origin[k-1] (k = 0 wraps from the last frame). UVs are bytes, so the deltas are taken mod 256."""
    n = len(origins)
    out = struct.pack("<i", n)
    for k in range(n):
        (x1, y1), (x0, y0) = origins[k], origins[k - 1]
        out += struct.pack("<hbb", ticks_per_frame, ((x1 - x0 + 128) % 256) - 128, ((y1 - y0 + 128) % 256) - 128)
    return out


def build_tmd(parts, uvmap, flips):
    """One TMD object per (track, polygon group): the bone's static polygons, and each flipbook's polygons (played
    by a UV animation). Objects of one bone share its vertices. Returns (tmd, object count, uv animations)."""
    objects, vpool, uvanims = [], bytearray(), []
    for pi, part in enumerate(parts):
        for tr in part.tracks:
            bone = part.model.bones[tr["bone"]]
            polys = bone["quads"] + bone["tris"]
            v_index = len(vpool) // 8
            for v in bone["verts"]:
                vpool += struct.pack("<4h", *[s16(c / SCALE * part.size) for c in v], 0)
            tr["objs"] = []
            for g in tr["groups"]:
                ks = [k for k, p in enumerate(polys) if part.poly_group(p) == g]
                prims = encode_prims([polys[k] for k in ks], [uvmap[(pi, tr["bone"], k)] for k in ks])
                obj = len(objects)
                tr["objs"].append(obj)
                objects.append((v_index, len(bone["verts"]), prims, len(ks)))
                if g is not None:
                    uvanims.append((obj, uv_keyframes(flips[(pi, tr["bone"], ks[0])],
                                                      max(1, round(part.texanim[g[0]]["step"] / part.rate)))))
    n = len(objects)
    prim_off = 28 * n
    vstart = prim_off + sum(len(o[2]) for o in objects)
    nstart = vstart + len(vpool)
    table, prims = bytearray(), bytearray()
    for v_index, nv, pr, np_ in objects:
        table += struct.pack("<IIIIIIi", vstart + 8 * v_index, nv, nstart, 1, prim_off + len(prims), np_, 0)
        prims += pr
    tmd = struct.pack("<III", 0x41, 0, n) + table + prims + vpool + struct.pack("<4h", 0, -4096, 0, 0)
    return tmd, n, uvanims


# ---------------------------------------------------------------- script


def compat_entries(dw1, entries):
    """Tech anchor rows {type, bone, x, y, z} -> packed list ended by type -1."""
    out = b"".join(struct.pack("<5h", e["type"], e["bone"], *e["offset"]) for e in entries)
    return out + struct.pack("<5h", -1, 0, 0, 0, 0)


def gen_script(a, tech, parts, uvanims):
    """Controller: faces the target until fire_frame, then spawns the parts' carriers at their frames and runs the
    hit (projectile / melee window / on the target at a tick). Carrier: caster, caster_ground, projectile,
    target or target_ground; spawns its tracks' objects at their first visible tick. Track object: one TMD
    object drawn by the shared routine at carrier transform + baked offset / rotation / scale (the tables are
    shared; each instance holds its table base, length and object). Returns the spawned objects in order."""
    fire = tech.get("fire_frame", 11)
    sounds = tech.get("sounds", {})
    by_frame = {}
    for i, part in enumerate(parts):
        if part.spec.get("on") != "hit":
            by_frame.setdefault(fire + part.spec.get("frame", 0) + part.delay, []).append(i)
    hit_parts = [i for i, p in enumerate(parts) if p.spec.get("on") == "hit"]
    hit = tech.get("hit", {"mode": "projectile"})
    end = fire + max([p.spec.get("frame", 0) + p.delay + p.ticks + 2 for p in parts] + [tech.get("timeout", 50)]) + 60
    L = ("l", 0)
    # --- start / init
    a.label("start")
    a.spawn(1, "inst_ctrl", INST_STRIDE)
    a.push_addr(("g", "compat"))
    a.sub("BTL_checkTechCompatibility")
    a.push_addr(("g", "ctrl_tick"))
    a.push_addr(("g", "ctrl_draw"))
    a.sub("BTL_initializeSubEffectInstructions")
    a.push_imm(sounds.get("start", -1))
    a.sub("BTL_playEFESound")
    a.ret()
    a.label("init")
    a.spawn(1, "inst_init", INST_STRIDE)
    for k, v in enumerate(tech.get("hit_box", [100, 700, 100])):
        a.set_imm(("g", "g_ext" if k == 0 else f"g_ext{k}"), v)
    for k, v in enumerate((104, 704, 104)):       # melee line test: [1] = extra height reach (Megaton Punch)
        a.set_imm(("g", "g_line" if k == 0 else f"g_line{k}"), v)
    for n, (obj, _) in enumerate(uvanims):        # flipbooks: UV animations, ticked by the engine from now on
        a.push_imm(obj)
        a.push_imm(0)
        a.push_addr(("g", f"uvkf{n}"))
        a.sub("BTL_initializeUVAnim")
    a.ret()
    # --- controller
    a.label("ctrl_tick")
    for f in sorted(f for f in by_frame if f < fire):   # parts before the fire frame (a charge: Terra Force's aura
        a.ld_imm(f)                                     # and the ball gathering over his head); none in older techs,
        a.br("ne", L, f"ctrl_pre_{f}")                  # whose script stays byte for byte the same
        # a part copies the controller's transform, which ctrl_fire sets at the anchor; before that it was unset,
        # and the ball gathered at the same spot whatever the anchor said (in game, 2026-10-31)
        a.sub("BTL_initializeEFETransform")
        for i in by_frame[f]:
            a.call(f"spawn_part{i}")
        a.label(f"ctrl_pre_{f}")
    a.ld_imm(fire)
    a.br("ge", L, "ctrl_fire")
    a.sub("BTL_faceTargetEntity")
    a.ret()
    a.label("ctrl_fire")
    a.ld_imm(fire)
    a.br("ne", L, "ctrl_events")
    a.sub("BTL_initializeEFETransform")
    a.set_imm(("g", "g_kill"), 0)
    a.set_imm(("g", "g_hit"), 0)
    a.push_imm(sounds.get("fire", -1))
    a.sub("BTL_playEFESound")
    a.label("ctrl_events")
    for f in sorted(f for f in by_frame if f >= fire):
        a.ld_imm(f)
        a.br("ne", L, f"ctrl_after_{f}")
        for i in by_frame[f]:
            a.call(f"spawn_part{i}")
        a.label(f"ctrl_after_{f}")
    if hit["mode"] == "target":            # beam-like: the hit lands on the target at a fixed tick
        a.ld_imm(fire + hit["frame"])
        a.br("ne", L, "ctrl_no_hit")
        a.push_imm(sounds.get("hit", -1))
        a.sub("BTL_playEFESound")
        for h in hit_parts:
            a.call(f"spawn_part{h}")
        a.label("ctrl_no_hit")
    if hit["mode"] == "melee":             # Megaton Punch style: a line from the anchor bone to the caster's feet
        a.ld_imm(fire + hit["from"])
        a.br("lt", L, "ctrl_no_hit")
        a.ld_imm(fire + hit["to"])
        a.br("gt", L, "ctrl_no_hit")
        a.ld_imm(0)
        a.br("ne", ("g", "g_hit"), "ctrl_no_hit")
        a.sub("BTL_initializeEFETransform")
        a.push_addr(("g", "g_line"))
        a.push_addr(("g", "g_hit"))
        a.push_addr(("g", "g_line"))
        a.sub("BTL_applyLineAttackHit")
        a.ld_imm(0)
        a.br("eq", ("g", "g_hit"), "ctrl_no_hit")
        a.push_imm(sounds.get("hit", -1))
        a.sub("BTL_playEFESound")
        for h in hit_parts:
            a.call(f"spawn_part{h}")
        a.label("ctrl_no_hit")
    a.ld_imm(end)
    a.br("lt", L, "ctrl_ret")
    a.set_imm(L, -1)
    a.label("ctrl_ret")
    a.label("ctrl_draw")
    a.ret()
    # --- shared track routines (instance: 0x34 table base, 0x38 length, 0x3C TMD object, 0x40 table index)
    if any(p.spec.get("hold_last") for p in parts):
        # hold_last: a projectile's tracks that run to the end of its animation keep their last frame until it dies
        # (Terra Force's ball ended 26 ticks after the throw, while it flies for up to 50)
        a.label("trk_tick_hold")
        a.ld_imm(0)
        a.br("ne", ("g", "g_kill"), "trk_die")
        a.ld(("l", 0x38))
        a.br("le", L, "trk_hold_ret")
        a.op("set", L)
        a.label("trk_hold_ret")
        a.ret()
    a.label("trk_tick_proj")               # tracks of a projectile die with it
    a.ld_imm(0)
    a.br("ne", ("g", "g_kill"), "trk_die")
    a.label("trk_tick")
    a.ld(("l", 0x38))
    a.br("gt", L, "trk_die")
    a.ret()
    a.label("trk_die")
    a.set_imm(L, -1)
    a.ret()
    a.label("trk_draw")
    a.ld(L)
    a.op("set", ("l", 0x40))
    a.ld(("l", 0x34))
    a.op("add", ("l", 0x40))
    a.ld_idx("tbl_c6", ("l", 0x40))        # hidden this tick: scale x == 0
    a.op("set", ("l", 0x28))
    a.ld_imm(0)
    a.br("eq", ("l", 0x28), "trk_ret")
    for c, off in ((7, 0x2C), (8, 0x30)):
        a.ld_idx(f"tbl_c{c}", ("l", 0x40))
        a.op("set", ("l", off))
    for src_off in (4, 0x10):              # carrier position and rotation (0, facing, 0)
        a.push_addr(("l", src_off))
        a.push_imm(src_off)
        a.push_imm(12)
        a.sub("BTL_copyFromParentTransform")
    for c in range(3):
        a.ld_idx(f"tbl_c{c}", ("l", 0x40))
        a.op("set", ("l", 0x1C + 4 * c))
    a.push_addr(("l", 0x10))
    a.push_addr(("l", 0x1C))
    a.sub("EFERotateVector")
    for c in range(3):
        a.ld(("l", 0x1C + 4 * c))
        a.op("add", ("l", 4 + 4 * c))
    for c, off, oper in ((3, 0x10, "set"), (4, 0x14, "add"), (5, 0x18, "set")):
        a.ld_idx(f"tbl_c{c}", ("l", 0x40))
        a.op(oper, ("l", off))
    a.push_var(("l", 0x3C))
    a.push_addr(("l", 0x28))
    a.sub("BTL_drawTMDYXZ")
    a.label("trk_ret")
    a.ret()
    # --- parts
    tables = [[] for _ in range(9)]
    spawns = []
    for i, part in enumerate(parts):
        at = part.spec.get("at", "caster")
        a.label(f"spawn_part{i}")
        a.spawn(1, f"inst_part{i}", INST_STRIDE)
        a.sub("BTL_initializeEFETransform")
        if at == "caster_ground":          # root bone = the caster's feet, facing kept
            a.push_imm(0)
            a.sub("BTL_setTransformToSourceBone")
        if at in ("target", "target_ground"):
            a.push_addr(("l", 4))
            a.sub("BTL_copyTargetEntityPosition")
            a.ld_imm(0x800)
            a.op("add", ("l", 0x14))       # face back toward the caster
        if at == "target":
            a.push_addr(("g", "g_size"))
            a.sub("BTL_getTargetDigimonSize")
            a.ld(("g", "g_size1"))          # height; DW1 y is down, so the middle of the body is -height/2
            a.op("set", ("l", 0x08))
            a.set_imm(("g", "g_tmp"), -2)
            a.ld(("g", "g_tmp"))
            a.op("div", ("l", 0x08))
        if at == "projectile":
            a.set_imm(("g", "g_kill"), 0)
        if hit["mode"] == "target" and i == (hit_parts or [None])[0]:
            a.sub("BTL_addAttackObjectToTarget")
        a.push_addr(("g", f"part{i}_tick"))
        a.push_addr(("g", "ctrl_draw"))
        a.sub("BTL_initializeSubEffectInstructions")
        a.ret()
        a.label(f"part{i}_tick")
        # a projectile spawned before the fire frame waits at the anchor until then (Terra Force's ball gathers over
        # his head and is thrown: one part, its model stored once)
        hold = max(0, fire - (fire + part.spec.get("frame", 0) + part.delay)) if at == "projectile" else 0
        a.ld_imm(part.ticks + 1 if at != "projectile" else tech.get("timeout", 50) + hold)
        a.br("gt", L, f"part{i}_die")
        for k, tr in enumerate(part.tracks):
            base = len(tables[0])
            for c in range(9):     # entry 0 repeats tick 1 (a track can be drawn once before its first tick)
                tables[c] += [tr["rows"][0][c]] + [r[c] for r in tr["rows"]]
            a.ld_imm(tr["start"] + 1)
            a.br("ne", L, f"part{i}_t{k}_skip")
            keep_last = at == "projectile" and part.spec.get("hold_last") and tr["start"] + len(tr["rows"]) == part.ticks
            for obj in tr["objs"]:
                a.call(f"spawn_o{obj}")
                spawns.append((obj, base, len(tr["rows"]), "hold" if keep_last else at == "projectile"))
            a.label(f"part{i}_t{k}_skip")
        if at == "projectile":
            if hold:
                # held: a hit on the caster stops only the controller (BTL_removeMoveEffect: the sub-effect
                # BTL_startEFE returned), so a ball not yet thrown goes with it; once thrown it flies on (2026-11-05,
                # the user: "make it so it can be interrupted if the ball hasnt been fired yet")
                a.ld_imm(hold)
                a.br("ge", L, f"part{i}_thrown")
                a.ld_imm(0)
                a.br("lt", ("g", "inst_ctrl"), f"part{i}_die")
                a.jmp(f"part{i}_ret")
                a.label(f"part{i}_thrown")
            a.push_addr(("g", "g_tgt"))
            a.sub("BTL_copyTargetEntityPosition")
            if tech.get("aim_middle"):
                # also steer the height, toward the middle of the target's body, reached as it arrives:
                # BTL_steerTransformTowardPoint turns it about y only, so Terra Force's ball, thrown from over his
                # head, flew level over the target. dy = (middle - ball y) * speed / horizontal distance per tick
                speed = tech.get("speed", 40)
                a.push_addr(("g", "g_size"))
                a.sub("BTL_getTargetDigimonSize")
                a.ld(("g", "g_size1"))
                a.op("set", ("g", "g_dy"))
                a.set_imm(("g", "g_tmp"), -2)
                a.ld(("g", "g_tmp"))
                a.op("div", ("g", "g_dy"))          # -height / 2 (DW1 y is down)
                a.ld(("g", "g_tgt1"))
                a.op("add", ("g", "g_dy"))          # the middle's y
                a.ld(("l", 0x08))
                a.op("sub", ("g", "g_dy"))          # minus the ball's y
                a.ld(("g", "g_tgt"))
                a.op("set", ("g", "g_dv"))
                a.ld(("l", 0x04))
                a.op("sub", ("g", "g_dv"))
                a.set_imm(("g", "g_dv1"), 0)
                a.ld(("g", "g_tgt2"))
                a.op("set", ("g", "g_dv2"))
                a.ld(("l", 0x0C))
                a.op("sub", ("g", "g_dv2"))
                a.push_addr(("g", "g_len"))
                a.push_addr(("g", "g_dv"))
                a.sub("BTL_getVectorLength")
                a.ld_imm(speed)
                a.br("le", ("g", "g_len"), f"part{i}_aimed")   # within one tick of it: straight to the middle
                a.ld_imm(speed)
                a.op("mul", ("g", "g_dy"))
                a.ld(("g", "g_len"))
                a.op("div", ("g", "g_dy"))
                a.label(f"part{i}_aimed")
                a.ld(("g", "g_dy"))
                a.op("add", ("l", 0x08))
            a.push_addr(("g", "g_tgt"))
            a.push_imm(tech.get("speed", 40))
            a.push_imm(tech.get("turn", 0x80))
            a.sub("BTL_steerTransformTowardPoint")
            a.push_addr(("g", "g_ext"))
            a.push_addr(("g", "g_hit"))
            a.sub("BTL_checkCollisionWithDefaultPower")
            a.ld_imm(0)
            a.br("eq", ("g", "g_hit"), f"part{i}_ret")
            a.push_imm(sounds.get("hit", -1))
            a.sub("BTL_playEFESound")
            for h in hit_parts:
                a.call(f"spawn_part{h}")
            a.jmp(f"part{i}_die")
        a.label(f"part{i}_ret")
        a.ret()
        a.label(f"part{i}_die")
        if at == "projectile":
            a.set_imm(("g", "g_kill"), 1)
        a.set_imm(L, -1)
        a.ret()
    for obj, base, length, proj in spawns:
        a.label(f"spawn_o{obj}")
        a.spawn(1, f"inst_o{obj}", INST_STRIDE)
        a.set_imm(("l", 0x34), base)
        a.set_imm(("l", 0x38), length)
        a.set_imm(("l", 0x3C), obj)
        a.push_addr(("g", "trk_tick_hold" if proj == "hold" else "trk_tick_proj" if proj else "trk_tick"))
        a.push_addr(("g", "trk_draw"))
        a.sub("BTL_initializeSubEffectInstructions")
        a.ret()
    for c in range(9):
        a.dat(f"tbl_c{c}", struct.pack(f"<{len(tables[c])}h", *tables[c]), 2)
    for n, (_, kf) in enumerate(uvanims):
        a.dat(f"uvkf{n}", kf)
    return [s[0] for s in spawns]


def load_parts(xdir, techs_json, tech_id):
    cfg = json.loads(Path(techs_json).read_text(encoding="utf-8"))
    tech = next(t for t in cfg["techs"] if t["id"] == tech_id)
    skills = {s["id"]: s for s in json.loads((Path(techs_json).parents[1] / "out/dw2_skills.json").read_text())}
    fx = skills[tech["dw2"]]["fx"]
    parts = []
    for spec in tech["parts"]:
        k = FX_KEYS[spec["fx"]]
        parts.append(Part(xdir, fx[k], fx[k + 3], spec))
    return tech, parts


def build_block(xdir, dw1, techs_json, tech_id, no_limit=False):
    tech, parts = load_parts(xdir, techs_json, tech_id)
    scale = tech.get("texture_scale", 0.5)
    prepared = prepare_texture(parts)
    while True:
        tex = build_texture(prepared, scale)
        if tex:
            break
        scale *= 0.9
        if scale < 0.15:
            raise SystemExit(f"{tech['name']}: effect textures do not fit one EFE slot even at 15 %")
    tim, uvmap, flips = tex
    tmd, nobj, uvanims = build_tmd(parts, uvmap, flips)
    a = Asm(E.sub_names(dw1))
    objs = gen_script(a, tech, parts, uvanims)
    n_ctx = 2 + len(parts) + len(objs)          # init dummy + controller + carriers + track objects
    free = struct.pack("<i", -1) + bytes(INST_STRIDE - 4)
    a.dat("compat", compat_entries(dw1, tech["anchors"]))
    for name in ["g_ext", "g_ext1", "g_ext2", "g_line", "g_line1", "g_line2", "g_hit", "g_kill", "g_tmp",
                 "g_size", "g_size1", "g_size2", "g_tgt", "g_tgt1", "g_tgt2"] \
            + (["g_dy", "g_dv", "g_dv1", "g_dv2", "g_len"] if tech.get("aim_middle") else []):
        a.dat(name, bytes(4))
    a.dat("inst_init", free)
    a.dat("inst_ctrl", free)
    for i in range(len(parts)):
        a.dat(f"inst_part{i}", free)
    for obj in objs:
        a.dat(f"inst_o{obj}", free)
    a.dat("uvanims", bytes(UVANIM_SIZE * nobj))
    a.dat("contexts", bytes(CONTEXT_SIZE * n_ctx))
    body, labels = a.link()
    body += bytes(-len(body) % 4)
    tmd_start = len(body)
    body += tmd
    tim_start = len(body)
    body += tim.build()
    hdr = struct.pack("<13i", labels["start"], labels["init"], labels["uvanims"], labels["contexts"],
                      labels["contexts"], tmd_start, tim_start, tim_start, len(body), len(body), 4, n_ctx,
                      0x100 + tech_id)
    block = hdr + bytes(body)
    resident = 0x34 + tim_start
    info = (f"script+data {tmd_start:#x}, TMD {tim_start - tmd_start:#x} ({nobj} objects, {len(uvanims)} flipbooks), "
            f"TIM {len(body) - tim_start:#x}")
    if len(block) > BLOCK and not no_limit:
        raise SystemExit(f"{tech['name']}: block is {len(block):#x} bytes (max {BLOCK:#x}): {info}")
    print(f"{tech['name']}: {len(parts)} parts, texture scale {scale:.2f}, palettes {tim.clut_rect[3]}, "
          f"block {len(block):#x} (resident {resident:#x}); {info}")
    return block + bytes(max(0, BLOCK - len(block)))


def main():
    a = [x for x in sys.argv[1:] if x != "--no-limit"]          # --no-limit: oversized blocks for previews only
    xdir, dw1, techs_json, tid, out = a[:5]
    Path(out).write_bytes(build_block(xdir, dw1, techs_json, int(tid, 0), "--no-limit" in sys.argv))


if __name__ == "__main__":
    main()
