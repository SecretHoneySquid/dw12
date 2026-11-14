# Parse DW2 Digimon index/model/animation files (layouts from games/dw2 src/main/{digidata,model,anim}.c) and export a posed OBJ + PNG textures.
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import tim as T  # noqa: E402

INDEX_FILES = (0xCB9, 0xCBA, 0xCBB)  # Digi_GetDataFileId


def decode_name(bs):
    out = ""
    for c in bs:
        if c == 0xFF:
            break
        out += str(c) if c < 10 else chr(55 + c) if c < 36 else chr(61 + c) if c < 62 else "?"
    return out


def load_index(xdir):
    """[(id, name, model_file, anim_files)] from the DigiData tables (stride 0x28)."""
    rows = []
    for fid in INDEX_FILES:
        b = (Path(xdir) / f"{fid:03X}.bin").read_bytes()
        p = struct.unpack_from("<I", b, 0)[0]
        while True:
            name_off, packed = struct.unpack_from("<iI", b, p)
            did = (packed >> 1) & 0x7FFF
            if did == 0:
                break
            anims = [max(a, 0) for a in struct.unpack_from("<11h", b, p + 8)]  # 11 slots, 0 = none (anim n is in slot n // 10)
            rows.append((did, decode_name(b[name_off:name_off + 32]), packed >> 16, anims))
            p += 0x28
    return rows


class Model:
    """Gfx_AttachModel layout: u32 timOffset, u32 relocated, u32 n, u32 vert[n], u32 norm[n], u32 poly[n], s32 depth[n], tex-anim."""

    def __init__(self, b):
        self.raw = b
        tim_off, _, n = struct.unpack_from("<III", b, 0)
        self.n = n
        vofs = struct.unpack_from(f"<{n}I", b, 12)
        nofs = struct.unpack_from(f"<{n}I", b, 12 + 4 * n)
        pofs = struct.unpack_from(f"<{n}I", b, 12 + 8 * n)
        self.depth = list(struct.unpack_from(f"<{n}i", b, 12 + 12 * n))
        self.texanim_off = 12 + 16 * n
        self.tim, _ = T.Tim.parse(b, tim_off)
        self.bones = []
        for i in range(n):
            verts = self._vec_block(vofs[i])
            norms = self._vec_block(nofs[i])
            p, quads, tris = pofs[i], [], []
            for semi, size, nv, dest in ((True, 0x14, 4, quads), (False, 0x14, 4, quads),
                                         (True, 0x10, 3, tris), (False, 0x10, 3, tris)):
                k = struct.unpack_from("<i", b, p)[0]
                p += 4
                for j in range(k):
                    r = b[p + j * size:p + (j + 1) * size]
                    uv = list(r[2 * nv:4 * nv])
                    clut, tpage = struct.unpack_from("<HH", r, 4 * nv)
                    dest.append({"v": list(r[:nv]), "n": list(r[nv:2 * nv]), "uv": list(zip(uv[0::2], uv[1::2])),
                                 "clut": clut, "tpage": tpage, "semi": semi})
                p += k * size
            self.bones.append({"verts": verts, "norms": norms, "quads": quads, "tris": tris})

    def _vec_block(self, off):
        n = struct.unpack_from("<h", self.raw, off)[0]  # 6-byte header whose first s16 is the count
        return [struct.unpack_from("<3h", self.raw, off + 6 + 6 * j) for j in range(n)]

    def parents(self):
        """Parent bone per bone from the depth list (Gfx_CalcModelBoneMatrices stack): -1 = model root."""
        stack, out = {}, []
        for i, d in enumerate(self.depth):
            out.append(stack.get(d - 1, -1) if d > 0 else -1)
            stack[d] = i
        return out

    def palette(self, clut):
        """16 colours for a primitive CLUT value: offsets from the slot origin, palette stored in the image rows."""
        row, x = clut >> 6, (clut & 0x3F) * 16
        words = struct.unpack_from("<16H", self.tim.image, row * self.tim.image_rect[2] * 2 + x * 2)
        return [((c & 31) * 255 // 31, ((c >> 5) & 31) * 255 // 31, ((c >> 10) & 31) * 255 // 31) for c in words]


class AnimFile:
    """Anim_StepModelAnim layout: u32 relocated, u32 poseTable[n], u32 animTable[...] ended by 1; poses are Rec18."""

    def __init__(self, b, n):
        self.raw, self.n = b, n
        self.pose_tables = struct.unpack_from(f"<{n}I", b, 4)
        self.anims, p = [], 4 + 4 * n
        while True:
            o = struct.unpack_from("<I", b, p)[0]
            if o == 1:
                break
            self.anims.append(o or None)
            p += 4

    def pose(self, bone, key):
        m = struct.unpack_from("<9h", self.raw, self.pose_tables[bone] + 0x18 * key)
        t = struct.unpack_from("<3h", self.raw, self.pose_tables[bone] + 0x18 * key + 0x12)
        return [list(m[0:3]), list(m[3:6]), list(m[6:9])], list(t)

    def frames(self, index):
        """List of per-frame key-index lists; stops at 0xFF (hold) or 0xFE (loop)."""
        off, out = self.anims[index], []
        if off is None:
            return out
        p = off
        while True:
            keys = list(self.raw[p:p + self.n])
            p += self.n
            out.append(keys)
            if self.raw[p] & 0x80:
                return out


def mat_mul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


def mat_vec(a, v):
    return [sum(a[i][k] * v[k] for k in range(3)) for i in range(3)]


def world_matrices(model, anim, keys):
    """Bone world transforms (R as floats, t) for one frame: world = parent * local (Gfx_CalcModelBoneMatrices)."""
    par, out = model.parents(), []
    for i in range(model.n):
        m, t = anim.pose(i, keys[i])
        r = [[x / 4096 for x in row] for row in m]
        if par[i] >= 0:
            pr, pt = out[par[i]]
            r, t = mat_mul(pr, r), [a + b for a, b in zip(mat_vec(pr, t), pt)]
        out.append((r, t))
    return out


def export_obj(model, mats, out_dir, stem):
    """Posed OBJ (Y flipped to up), one material per CLUT, one PNG per palette."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    w, h = model.tim.width_px, model.tim.height
    idx = model.tim.indices()
    cluts = sorted({p["clut"] for b in model.bones for p in b["quads"] + b["tris"]})
    mtl = []
    for c in cluts:
        pal = model.palette(c)
        T.write_png(out_dir / f"{stem}_clut{c:04x}.png", w, h, [[pal[idx[y * w + x]] for x in range(w)] for y in range(h)])
        mtl += [f"newmtl clut{c:04x}", "Kd 1 1 1", f"map_Kd {stem}_clut{c:04x}.png", ""]
    (out_dir / f"{stem}.mtl").write_text("\n".join(mtl))
    lines, vt, vbase, nfaces = [f"mtllib {stem}.mtl"], [], 1, 0
    for b, (r, t) in zip(model.bones, mats):
        for v in b["verts"]:
            x, y, z = [a + c for a, c in zip(mat_vec(r, v), t)]
            lines.append(f"v {x:.3f} {-y:.3f} {-z:.3f}")
        groups = {}
        for p in b["quads"] + b["tris"]:
            groups.setdefault(p["clut"], []).append(p)
        for c, prims in groups.items():
            lines.append(f"usemtl clut{c:04x}")
            for p in prims:
                ids = []
                for vi, (u, vv) in zip(p["v"], p["uv"]):
                    vt.append(f"vt {(u + 0.5) / w:.5f} {1 - (vv + 0.5) / h:.5f}")
                    ids.append(f"{vbase + vi}/{len(vt)}")
                if len(ids) == 4:  # PS1 quad vertex order 0,1,3,2 around the edge
                    ids = [ids[0], ids[1], ids[3], ids[2]]
                lines.append("f " + " ".join(reversed(ids)))
                nfaces += 1
        vbase += len(b["verts"])
    (out_dir / f"{stem}.obj").write_text("\n".join(lines[:1] + vt + lines[1:]) + "\n")
    return nfaces


def main():
    a = sys.argv[1:]
    if len(a) == 2 and a[0] == "list":
        for did, name, model, anims in load_index(a[1]):
            print(f"{did:#05x} {name:18s} model {model:#05x} anims {[hex(x) for x in anims if x]}")
    elif len(a) >= 4 and a[0] == "export":
        xdir, did, out = a[1], int(a[2], 0), a[3]
        anim_no = int(a[4]) if len(a) > 4 else 0
        frame = int(a[5]) if len(a) > 5 else 0
        row = next(r for r in load_index(xdir) if r[0] == did)
        model = Model((Path(xdir) / f"{row[2]:03X}.bin").read_bytes())
        anim = AnimFile((Path(xdir) / f"{row[3][anim_no // 10]:03X}.bin").read_bytes(), model.n)
        frames = anim.frames(anim_no % 10)
        mats = world_matrices(model, anim, frames[frame])
        # (DW2's short names hold a glyph decode_name prints as "?", e.g. "M?Garurumon", which Windows refuses in a file name)
        stem = f"dw2_{''.join(c if c.isalnum() else '_' for c in row[1].lower())}_a{anim_no}f{frame}"
        nf = export_obj(model, mats, out, stem)
        print(f"{row[1]} (id {did:#x}): {model.n} bones, parents {model.parents()}, "
              f"anim {anim_no} has {len(frames)} frames; wrote {nf} faces to {Path(out) / stem}.obj")
    else:
        sys.exit("usage: dw2_model.py list <extracted dir>\n"
                 "       dw2_model.py export <extracted dir> <digimon id> <out dir> [anim] [frame]")


if __name__ == "__main__":
    main()
