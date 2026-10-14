# Read/write DW1 .MMD files (Sony TMD + animation table) byte-exactly, decode/encode animation opcodes, strip texture-copy ops.
import math
import re
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

# ---------------------------------------------------------------- per-type tables from the decomp's C source


def load_types(dw1_root):
    """[(stem, boneCount, skeleton)] indexed by Digimon type, parsed from src/main/model.c and src/main/main.c."""
    model_c = (Path(dw1_root) / "src/main/model.c").read_text(encoding="utf-8")
    main_c = (Path(dw1_root) / "src/main/main.c").read_text(encoding="utf-8")
    stems = dict(re.findall(r'char (STR_DIGIMON_FILE_NAME_\w+)\[\] = "(\w+)";', model_c))
    order = re.findall(r"STR_DIGIMON_FILE_NAME_\w+",
                       re.search(r"PTR_DIGIMON_FILE_NAMES\[180\] = \{(.*?)\};", model_c, re.S).group(1))
    skels = re.findall(r"SKELETON_\w+|NULL", re.search(r"DIGIMON_SKELETONS\[180\] = \{(.*?)\};", model_c, re.S).group(1))
    bones = [int(v, 16) for v in re.findall(r"DIGIMON_PARA_NAME\(\w+\)\s*\n\s*(0x[0-9a-fA-F]+),", main_c)]
    if not (len(order) == len(skels) == len(bones) == 180):
        raise ValueError(f"table parse failed: {len(order)} names, {len(skels)} skeletons, {len(bones)} boneCounts")
    return [(stems[o], bones[i], skels[i]) for i, o in enumerate(order)]


def mmd_path(disk_root, typ, stem):
    return Path(disk_root) / "CHDAT" / f"MMD{typ // 30}" / f"{stem}.MMD"


# ---------------------------------------------------------------- TMD


class Tmd:
    """objects: dicts with prims (raw bytes), nprims, v_index, nv, n_index, nn, scale.
    vpool / npool: raw SVECTOR pools (8 B each); objects index into them (they may share/overlap)."""

    def __init__(self, tid, flags, objects, vpool, npool):
        self.tid, self.flags, self.objects, self.vpool, self.npool = tid, flags, objects, vpool, npool

    @classmethod
    def parse(cls, b, base=0):
        tid, flags, nobj = struct.unpack_from("<III", b, base)
        if tid != 0x41 or flags != 0:
            raise ValueError(f"unsupported TMD id={tid:#x} flags={flags}")
        objs = base + 12
        rows = [struct.unpack_from("<IIIIIIi", b, objs + i * 28) for i in range(nobj)]
        vstart = min(r[0] for r in rows)
        vend = max(r[0] + r[1] * 8 for r in rows)
        nstart = min(r[2] for r in rows)
        nend = max(r[2] + r[3] * 8 for r in rows)
        objects = []
        for vt, nv, nt, nn, pt, npr, scale in rows:
            p = objs + pt
            for _ in range(npr):
                p += 4 + b[p + 1] * 4
            objects.append({"prims": bytes(b[objs + pt:p]), "nprims": npr, "v_index": (vt - vstart) // 8, "nv": nv,
                            "n_index": (nt - nstart) // 8, "nn": nn, "scale": scale})
        tmd = cls(tid, flags, objects, bytes(b[objs + vstart:objs + vend]), bytes(b[objs + nstart:objs + nend]))
        tmd.end = objs + max(vend, nend, max(r[4] for r in rows))  # for callers checking packing
        return tmd

    def build(self):
        """Layout used by every retail MMD: header, object table, all prim blocks, vertex pool, normal pool."""
        n = len(self.objects)
        prim_off = 28 * n
        vstart = prim_off + sum(len(o["prims"]) for o in self.objects)
        nstart = vstart + len(self.vpool)
        table, prims = bytearray(), bytearray()
        for o in self.objects:
            table += struct.pack("<IIIIIIi", vstart + o["v_index"] * 8, o["nv"], nstart + o["n_index"] * 8, o["nn"],
                                 prim_off + len(prims), o["nprims"], o["scale"])
            prims += o["prims"]
        return struct.pack("<III", self.tid, self.flags, n) + bytes(table) + bytes(prims) + self.vpool + self.npool


# ---------------------------------------------------------------- animation block


class AnimBlock:
    """table: per animId, index into `anims` or None; anims: raw blobs in file order (shared entries reuse an index)."""

    def __init__(self, table, anims):
        self.table, self.anims = table, anims

    @classmethod
    def parse(cls, b, base, end):
        first = struct.unpack_from("<I", b, base)[0] // 4
        offs = list(struct.unpack_from(f"<{first}I", b, base))
        starts = sorted(set(o for o in offs if o))
        if starts[0] != first * 4:
            raise ValueError("animation table is not followed directly by the first animation")
        bounds = starts[1:] + [end - base]
        anims = [bytes(b[base + s:base + e]) for s, e in zip(starts, bounds)]
        index = {s: i for i, s in enumerate(starts)}
        return cls([index[o] if o else None for o in offs], anims)

    def build(self):
        pos, offs = 4 * len(self.table), []
        for a in self.anims:
            offs.append(pos)
            pos += len(a)
        table = struct.pack(f"<{len(self.table)}I", *[offs[i] if i is not None else 0 for i in self.table])
        return table + b"".join(self.anims)


def decode_anim(blob, bones):
    """Opcode stream format from src/main/anim.c (startAnimation / tickAnimation)."""
    w = list(struct.unpack(f"<{len(blob) // 2}H", blob[:len(blob) // 2 * 2]))
    head = w[0]
    per_bone = 9 if head & 0x8000 else 6
    pose_end = 1 + (bones - 1) * per_bone
    sizes = {0x1000: 1, 0x2000: 2, 0x3000: 4, 0x4000: 2}
    names = {0x1000: "loop", 0x2000: "endloop", 0x3000: "texmove", 0x4000: "sound"}
    ops, pos, last_frame = [], pose_end, 0
    # Frames never go backwards inside a stream; the last animation of a file can be followed by
    # junk padding (e.g. 0x0000 0xCDCD), which is kept verbatim as `tail`.
    while pos < len(w):
        word, op, frame = w[pos], w[pos] & 0xF000, w[pos] & 0x0FFF
        if op == 0x1000:  # loop start: low byte is a repeat count (0xFF = forever), not a frame
            frame = last_frame
        if frame < last_frame or (op != 0 and op not in sizes):
            break
        if op == 0x0000:
            p, records, ok = pos + 1, [], True
            while p < len(w) and w[p] & 0x8000:
                ins = w[p]
                n = sum(1 for k in range(9) if ins & (0x4000 >> k))
                if p + 2 + n > len(w):
                    ok = False
                    break
                records.append((ins, w[p + 1], tuple(w[p + 2:p + 2 + n])))
                p += 2 + n
            if not ok:
                break
            ops.append(("key", word, records))
            pos = p
        else:
            if pos + sizes[op] > len(w):
                break
            ops.append((names[op], *w[pos:pos + sizes[op]]))
            pos += sizes[op]
        last_frame = frame
    tail = struct.pack(f"<{len(w) - pos}H", *w[pos:]) + blob[len(blob) // 2 * 2:]
    return {"head": head, "pose": w[1:pose_end], "ops": ops, "tail": tail}


def encode_anim(a):
    w = [a["head"], *a["pose"]]
    for op in a["ops"]:
        if op[0] == "key":
            w.append(op[1])
            for ins, div, vals in op[2]:
                w += [ins, div, *vals]
        else:
            w += list(op[1:])
    return struct.pack(f"<{len(w)}H", *w) + a["tail"]


def strip_texmove(a):
    """Drop texture-copy (0x3xxx) ops; returns how many were removed."""
    before = len(a["ops"])
    a["ops"] = [op for op in a["ops"] if op[0] != "texmove"]
    return before - len(a["ops"])


def strip_texmove_mmd(data, bones):
    """An MMD with every animation's texture copies dropped (a new species' texture has none of its template's eye
    and mouth frames, so they would paste rectangles at the template's places). Animations without any are kept
    byte for byte. Returns (data, number removed)."""
    mmd = Mmd.parse(data)
    removed = 0
    for i, blob in enumerate(mmd.anim.anims):
        a = decode_anim(blob, bones)
        n = strip_texmove(a)
        if n:
            mmd.anim.anims[i] = encode_anim(a)
            removed += n
    return (mmd.build() if removed else data), removed


# ---------------------------------------------------------------- MMD


class Mmd:
    def __init__(self, tmd, anim):
        self.tmd, self.anim = tmd, anim

    @classmethod
    def parse(cls, b):
        t0, a0 = struct.unpack_from("<II", b, 0)
        if t0 != 8:
            raise ValueError("TMD not at offset 8")
        tmd = Tmd.parse(b, t0)
        if tmd.end != a0:
            raise ValueError(f"TMD ends at {tmd.end:#x}, animations start at {a0:#x}")
        return cls(tmd, AnimBlock.parse(b, a0, len(b)))

    def build(self):
        tmd = self.tmd.build()
        return struct.pack("<II", 8, 8 + len(tmd)) + tmd + self.anim.build()


# ---------------------------------------------------------------- primitives, skeleton, pose, OBJ export

# (mode & ~3, flag) -> (quad, byte offsets of the vertex indices after the 4-byte header). TMD layouts for the
# combinations seen in DW1 data; UVs sit at +0/+4/+8/+12 (u, v), CBA at +2, TSB at +6.
PRIM_LAYOUTS = {
    (0x24, 0): (False, (14, 16, 18)),      # flat textured tri, lit:   uv x3, n0 v0 v1 v2
    (0x24, 1): (False, (16, 18, 20)),      # flat textured tri, unlit: uv x3, rgb, v0 v1 v2
    (0x2C, 0): (True, (18, 20, 22, 24)),   # flat textured quad, lit:  uv x4, n0 v0 v1 v2 v3
    (0x2C, 1): (True, (20, 22, 24, 26)),   # flat textured quad, unlit
    (0x34, 0): (False, (14, 18, 22)),      # gouraud textured tri: uv x3, (n v) x3
    (0x3C, 0): (True, (18, 22, 26, 30)),   # gouraud textured quad: uv x4, (n v) x4
}


def decode_prims(blob):
    """Textured primitives of one TMD object: dicts with verts, uvs, cba, tsb, mode. Untextured ones are skipped."""
    out, p = [], 0
    while p < len(blob):
        olen, ilen, flag, mode = blob[p:p + 4]
        body = blob[p + 4:p + 4 + ilen * 4]
        lay = PRIM_LAYOUTS.get((mode & ~3, flag))
        if mode & 4 and lay:
            quad, vofs = lay
            n = 4 if quad else 3
            out.append({"mode": mode, "verts": [struct.unpack_from("<H", body, o)[0] for o in vofs],
                        "uvs": [(body[4 * i], body[4 * i + 1]) for i in range(n)],
                        "cba": struct.unpack_from("<H", body, 2)[0], "tsb": struct.unpack_from("<H", body, 6)[0]})
        p += 4 + ilen * 4
    return out


def load_skeleton(dw1_root, name):
    """[(objIndex, parentIndex)] for SKELETON_<name> from src/main/model.c (-1 = none)."""
    src = (Path(dw1_root) / "src/main/model.c").read_text(encoding="utf-8")
    body = re.search(rf"SkeletonBone {name}\[\d+\] = \{{(.*?)\}};", src, re.S).group(1)
    s8 = lambda v: v - 256 if v > 127 else v  # noqa: E731
    return [(s8(int(a, 16)), s8(int(b, 16))) for a, b in re.findall(r"\{ (0x[0-9a-f]+), (0x[0-9a-f]+) \}", body)]


def rot_matrix(rx, ry, rz):
    """PsyQ RotMatrix (decoded from libgte asm): R = Rx * Ry * Rz, 4096 units = 360 degrees."""
    a = [v * 2 * math.pi / 4096 for v in (rx, ry, rz)]
    sx, sy, sz = (math.sin(v) for v in a)
    cx, cy, cz = (math.cos(v) for v in a)
    return [[cz * cy, -sz * cy, sy],
            [sz * cx + cz * sy * sx, cz * cx - sz * sy * sx, -cy * sx],
            [sz * sx - cz * sy * cx, cz * sx + sz * sy * cx, cy * cx]]


def bind_pose(blob, bones):
    """Per-bone (rot, loc, scale) from the start of an animation record (startAnimation); bone 0 = identity."""
    a = decode_anim(blob, bones)
    per = 9 if a["head"] & 0x8000 else 6
    s16 = [v - 65536 if v > 32767 else v for v in a["pose"]]
    pose = [((0, 0, 0), (0, 0, 0), (4096, 4096, 4096))]
    for i in range(bones - 1):
        r = s16[i * per:(i + 1) * per]
        sc, rest = (tuple(r[:3]), r[3:]) if per == 9 else ((4096, 4096, 4096), r)
        pose.append((tuple(rest[:3]), tuple(rest[3:6]), sc))
    return pose


def world_matrices(skel, pose):
    """GsCOORDINATE2 chain: world = parent * (R * S, t). Parents may come after children (GsGetLws walks the chain)."""
    out = [None] * len(skel)

    def calc(b):
        if out[b] is None:
            (obj, parent), (rot, loc, sc) = skel[b], pose[b]
            r = rot_matrix(*rot)
            r = [[r[i][j] * sc[j] / 4096 for j in range(3)] for i in range(3)]
            t = list(loc)
            if parent >= 0:
                pr, pt = calc(parent)
                r = [[sum(pr[i][k] * r[k][j] for k in range(3)) for j in range(3)] for i in range(3)]
                t = [sum(pr[i][k] * loc[k] for k in range(3)) + pt[i] for i in range(3)]
            out[b] = (r, t)
        return out[b]

    for b in range(min(len(skel), len(pose))):
        calc(b)
    return out[:min(len(skel), len(pose))]


def export_obj(mmd, tim, skel, mats, out_dir, stem):
    import tim as T
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    w, h, idx = tim.width_px, tim.height, tim.indices()
    obj_bone = {o: b for b, (o, _) in enumerate(skel) if o >= 0}
    lines, vt, vbase, mats_used, nf = [], [], 1, set(), 0
    for oi, o in enumerate(mmd.tmd.objects):
        r, t = mats[obj_bone[oi]]
        for j in range(o["nv"]):
            v = struct.unpack_from("<3h", mmd.tmd.vpool, (o["v_index"] + j) * 8)
            x, y, z = [sum(r[i][k] * v[k] for k in range(3)) + t[i] for i in range(3)]
            lines.append(f"v {x:.3f} {-y:.3f} {-z:.3f}")
        for p in decode_prims(o["prims"]):
            row = (p["cba"] - 0x7A00) >> 6
            mats_used.add(row)
            lines.append(f"usemtl row{row}")
            ids = []
            for vi, (u, vv) in zip(p["verts"], p["uvs"]):
                vt.append(f"vt {(u + 0.5) / w:.5f} {1 - (vv + 0.5) / h:.5f}")
                ids.append(f"{vbase + vi}/{len(vt)}")
            if len(ids) == 4:
                ids = [ids[0], ids[1], ids[3], ids[2]]
            lines.append("f " + " ".join(reversed(ids)))
            nf += 1
        vbase += o["nv"]
    mtl = []
    for row in sorted(mats_used):
        pal = tim.palette(row)
        T.write_png(out_dir / f"{stem}_row{row}.png", w, h, [[pal[idx[y * w + x]][:3] for x in range(w)] for y in range(h)])
        mtl += [f"newmtl row{row}", "Kd 1 1 1", f"map_Kd {stem}_row{row}.png", ""]
    (out_dir / f"{stem}.mtl").write_text("\n".join(mtl))
    (out_dir / f"{stem}.obj").write_text("\n".join([f"mtllib {stem}.mtl"] + vt + lines) + "\n")
    return nf


# ---------------------------------------------------------------- CLI


def roundtrip(disk_root, dw1_root):
    types = load_types(dw1_root)
    seen, raw_bad, anim_bad, n_anims = set(), [], [], 0
    tails_last, tails_other, texmoves = 0, [], 0
    for typ, (stem, bones, _) in enumerate(types):
        path = mmd_path(disk_root, typ, stem)
        if stem in seen or not path.exists():
            continue
        seen.add(stem)
        b = path.read_bytes()
        m = Mmd.parse(b)
        if m.build() != b:
            raw_bad.append(stem)
        for i, blob in enumerate(m.anim.anims):
            n_anims += 1
            try:
                a = decode_anim(blob, bones)
            except (ValueError, IndexError) as e:
                anim_bad.append(f"{stem}#{i}: {e}")
                continue
            if encode_anim(a) != blob:
                anim_bad.append(f"{stem}#{i}")
            if a["tail"]:
                if i == len(m.anim.anims) - 1:
                    tails_last += 1
                else:
                    tails_other.append(f"{stem}#{i}:{len(a['tail'])}B")
            texmoves += sum(1 for op in a["ops"] if op[0] == "texmove")
    print(f"MMD raw round trip: {len(seen) - len(raw_bad)}/{len(seen)} byte-identical" + (f", failed {raw_bad}" if raw_bad else ""))
    print(f"animation decode/encode: {n_anims - len(anim_bad)}/{n_anims} identical" + (f", failed {anim_bad[:10]}" if anim_bad else ""))
    print(f"padding tails: {tails_last} on a file's last animation, {len(tails_other)} elsewhere"
          + (f" {tails_other[:10]}" if tails_other else "") + f" | texmove ops in all files: {texmoves}")
    return not raw_bad and not anim_bad


def export(disk_root, dw1_root, typ, out_dir, anim_id=0):
    import tim as T
    stem, bones, skel_name = load_types(dw1_root)[typ]
    mmd = Mmd.parse(mmd_path(disk_root, typ, stem).read_bytes())
    tim, _ = T.read_alltim_slot((Path(disk_root) / "CHDAT/ALLTIM.TIM").read_bytes(), typ)
    skel = load_skeleton(dw1_root, skel_name)
    blob = mmd.anim.anims[mmd.anim.table[anim_id]]
    mats = world_matrices(skel, bind_pose(blob, bones))
    name = f"dw1_{stem.lower()}_a{anim_id}"
    nf = export_obj(mmd, tim, skel, mats, out_dir, name)
    print(f"{stem} (type {typ}, {skel_name}, {bones} bones): wrote {nf} faces to {Path(out_dir) / name}.obj")


def main():
    a = sys.argv[1:]
    if len(a) == 3 and a[0] == "roundtrip":
        sys.exit(0 if roundtrip(a[1], a[2]) else 1)
    if len(a) in (5, 6) and a[0] == "export":
        export(a[1], a[2], int(a[3], 0), a[4], int(a[5]) if len(a) == 6 else 0)
        return
    sys.exit("usage: python dw1_mmd.py roundtrip <disks/us> <dw1 decomp root>\n"
             "       python dw1_mmd.py export <disks/us> <dw1 decomp root> <type> <out dir> [animId]")


if __name__ == "__main__":
    main()
