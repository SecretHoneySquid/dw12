# Convert a DW2 Digimon model onto a DW1 Digimon with the same bone structure: writes a new DW1 .MMD + ALLTIM.TIM (+ preview OBJ).
import math
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_mmd as M  # noqa: E402
import dw2_model as D  # noqa: E402
import tim as T  # noqa: E402

SCALE = 5.11          # DW2 units per DW1 unit (measured on Agumon and Greymon, NOTES section 9)
RIGHT_HALF_FROM = 112  # DW2 texture rows 112..239 go to the right half of the DW1 texture
CBA_BASE = 0x7A00      # DW1 CLUT row 0 at (0, 488)
MAX_MMD = 97812        # largest MMD the retail game already loads (ETEM.MMD)
PARTNER_BUFFER = 0x18800


def mesh_dfs(skel):
    """DW1 skeleton bones that carry a mesh, in depth-first order, with their depth among mesh bones."""
    kids = {}
    for i, (o, p) in enumerate(skel):
        kids.setdefault(p, []).append(i)
    order = []

    def walk(b, d):
        if skel[b][0] >= 0:
            order.append((b, d))
            d += 1
        for k in kids.get(b, []):
            walk(k, d)
    for r in kids[-1]:
        walk(r, 0)
    return order


def inv_apply(r, t, p):
    """Express world point p in the frame (r, t): r^T (p - t)."""
    d = [a - b for a, b in zip(p, t)]
    return [sum(r[k][i] * d[k] for k in range(3)) for i in range(3)]


def s16(v):
    return max(-32768, min(32767, int(round(v))))


def build_texture(model, base_tim):
    """DW2 128x256 4bpp (palettes in rows 240+) -> DW1 256x128 4bpp; returns (Tim, clut value -> CLUT row)."""
    src = model.tim
    sw = src.width_px
    idx = src.indices()
    out = bytearray(256 * 128)
    for y in range(128):
        out[y * 256:y * 256 + sw] = idx[y * sw:(y + 1) * sw]
        ry = y + RIGHT_HALF_FROM
        out[y * 256 + 128:y * 256 + 128 + sw] = idx[ry * sw:(ry + 1) * sw]
    image = bytes(out[i] | (out[i + 1] << 4) for i in range(0, len(out), 2))
    cluts = sorted({p["clut"] for b in model.bones for p in b["quads"] + b["tris"]})
    if len(cluts) > 15:
        raise SystemExit(f"{len(cluts)} palettes; DW1 has 15 usable CLUT rows (row 15 is the flattened sprite's)")
    rows = []
    for c in cluts:
        row, x = c >> 6, (c & 0x3F) * 16
        rows.append(src.image[row * src.image_rect[2] * 2 + x * 2:row * src.image_rect[2] * 2 + x * 2 + 32])
    rows += [rows[0]] * (16 - len(rows))
    tim = T.Tim(0, base_tim.image_rect, image, base_tim.clut_rect[:2] + (16, 16), b"".join(rows), base_tim.flag_bits)
    return tim, {c: i for i, c in enumerate(cluts)}


def place_uvs(uvs):
    vs = [v for _, v in uvs]
    if max(vs) < 128:
        return [(u, v) for u, v in uvs]
    if min(vs) >= RIGHT_HALF_FROM:
        return [(u + 128, v - RIGHT_HALF_FROM) for u, v in uvs]
    raise ValueError(f"primitive spans texture rows {min(vs)}..{max(vs)}; needs UV-island repacking")


def encode_prim(p, clut_row, tsb):
    cba = CBA_BASE + 64 * clut_row
    uv = place_uvs(p["uv"])
    if len(p["v"]) == 4:  # GT4: mode 0x3C, olen 12, ilen 8, flag 0
        head = bytes((12, 8, 0, 0x3C))
        body = struct.pack("<BBH BBH BBH BBH", uv[0][0], uv[0][1], cba, uv[1][0], uv[1][1], tsb,
                           uv[2][0], uv[2][1], 0, uv[3][0], uv[3][1], 0)
        body += struct.pack("<8H", *[x for k in range(4) for x in (p["n"][k], p["v"][k])])
    else:                 # GT3: mode 0x34, olen 9, ilen 6, flag 0
        head = bytes((9, 6, 0, 0x34))
        body = struct.pack("<BBH BBH BBH", uv[0][0], uv[0][1], cba, uv[1][0], uv[1][1], tsb, uv[2][0], uv[2][1], 0)
        body += struct.pack("<6H", *[x for k in range(3) for x in (p["n"][k], p["v"][k])])
    return head + body


def main():
    if len(sys.argv) != 7:
        sys.exit("usage: python dw1_skin_from_dw2.py <dw2 extracted dir> <dw2 id> <dw1 disks/us> <dw1 decomp root> <dw1 type> <out dir>")
    xdir, did, disk, dw1, typ, out = sys.argv[1], int(sys.argv[2], 0), sys.argv[3], sys.argv[4], int(sys.argv[5], 0), Path(sys.argv[6])

    # --- sources
    row = next(r for r in D.load_index(xdir) if r[0] == did)
    model = D.Model((Path(xdir) / f"{row[2]:03X}.bin").read_bytes())
    anim2 = D.AnimFile((Path(xdir) / f"{row[3][0]:03X}.bin").read_bytes(), model.n)
    ref2 = D.world_matrices(model, anim2, anim2.frames(0)[0])
    stem, bones, skel_name = M.load_types(dw1)[typ]
    mmd = M.Mmd.parse(M.mmd_path(disk, typ, stem).read_bytes())
    alltim = bytearray((Path(disk) / "CHDAT/ALLTIM.TIM").read_bytes())
    base_tim, _ = T.read_alltim_slot(alltim, typ)
    skel = M.load_skeleton(dw1, skel_name)
    w1 = M.world_matrices(skel, M.bind_pose(mmd.anim.anims[mmd.anim.table[0]], bones))

    # --- bone correspondence: DW2 bone i == i-th DW1 mesh bone in depth-first order
    order = mesh_dfs(skel)
    if [d for _, d in order] != model.depth:
        raise SystemExit(f"bone structure differs: DW1 {[d for _, d in order]} vs DW2 {model.depth}")
    par2 = model.parents()

    # --- joint offset corrections: DW2 joint position vs DW1 joint position, in the mesh-parent frame (DW2 units).
    # Roots are skipped: their placement is animated, so a root difference is pose, not rig (the DW2-Greymon control
    # conversion shows non-zero root offsets but none elsewhere).
    fixes = []
    for i, (b1, _) in enumerate(order):
        if par2[i] < 0:
            fixes.append([0, 0, 0])
            continue
        else:
            p1 = order[par2[i]][0]
            want = inv_apply(ref2[par2[i]][0], ref2[par2[i]][1], ref2[i][1])            # DW2 child joint in parent frame
            have = [SCALE * x for x in inv_apply(w1[p1][0], w1[p1][1], w1[b1][1])]    # DW1 child joint in parent frame
            r_rel = [[sum(w1[p1][0][k][a] * w1[b1][0][k][b] for k in range(3)) for b in range(3)] for a in range(3)]
            d = [a - b for a, b in zip(want, have)]
            c = [sum(r_rel[k][j] * d[k] for k in range(3)) for j in range(3)]       # into the child's own frame
        length = math.dist(want, [0, 0, 0]) or 1
        fixes.append(c if math.dist(d, [0, 0, 0]) > max(8.0, 0.02 * length) else [0, 0, 0])

    # --- TIM and TMD objects
    tim, clut_rows = build_texture(model, base_tim)
    tsb = M.decode_prims(mmd.tmd.objects[0]["prims"])[0]["tsb"]
    objects, vpool, npool = [None] * len(mmd.tmd.objects), bytearray(), bytearray()
    for i, (b1, _) in enumerate(order):
        bone = model.bones[i]
        oi = skel[b1][0]
        v_index, n_index = len(vpool) // 8, len(npool) // 8
        for v in bone["verts"]:
            vpool += struct.pack("<4h", *[s16((a + f) / SCALE) for a, f in zip(v, fixes[i])], 0)
        for n in bone["norms"]:
            npool += struct.pack("<4h", *n, 0)
        prims = b"".join(encode_prim(p, clut_rows[p["clut"]], tsb) for p in bone["quads"] + bone["tris"])
        objects[oi] = {"prims": prims, "nprims": len(bone["quads"]) + len(bone["tris"]), "v_index": v_index,
                       "nv": len(bone["verts"]), "n_index": n_index, "nn": len(bone["norms"]), "scale": 0}
    new_tmd = M.Tmd(mmd.tmd.tid, mmd.tmd.flags, objects, bytes(vpool), bytes(npool))

    # --- animations: keep DW1's, minus texture copies (they would scramble the new texture)
    stripped, blobs = 0, []
    for blob in mmd.anim.anims:
        a = M.decode_anim(blob, bones)
        stripped += M.strip_texmove(a)
        blobs.append(M.encode_anim(a))
    new = M.Mmd(new_tmd, M.AnimBlock(mmd.anim.table, blobs))
    data = new.build()

    # --- checks
    again = M.Mmd.parse(data)
    assert again.build() == data, "re-parse round trip failed"
    for blob in again.anim.anims:
        M.decode_anim(blob, bones)
    slot = T.build_alltim_slot(tim)
    problems = []
    if len(data) > MAX_MMD:
        problems.append(f"MMD {len(data)} B > {MAX_MMD} B (largest retail MMD)")
    if len(data) > PARTNER_BUFFER:
        problems.append(f"MMD {len(data)} B > partner buffer {PARTNER_BUFFER} B")
    orig_size = len(M.mmd_path(disk, typ, stem).read_bytes())
    alloc = (orig_size + 2047) // 2048 * 2048
    alltim[typ * T.ALLTIM_SLOT:(typ + 1) * T.ALLTIM_SLOT] = slot

    out.mkdir(parents=True, exist_ok=True)
    (out / f"{stem}.MMD").write_bytes(data)
    (out / "ALLTIM.TIM").write_bytes(alltim)
    nf = M.export_obj(new, tim, skel, w1, out / "preview", f"{stem.lower()}_converted")

    print(f"DW2 {row[1]} (id {did:#x}, model {row[2]:#x}) -> DW1 {stem} (type {typ}, {skel_name})")
    print(f"  joint fixes (DW2 units, bone-local): " + ", ".join(f"bone {i}: {[round(x) for x in f]}" for i, f in enumerate(fixes) if any(f)))
    print(f"  TMD {len(new_tmd.build())} B, {sum(o['nprims'] for o in objects)} prims, {len(vpool) // 8} verts, {len(npool) // 8} normals, "
          f"{len(clut_rows)} CLUT rows; texture slot {len(tim.build())} B")
    print(f"  animations: {len(blobs)} streams, {stripped} texture-copy ops stripped")
    print(f"  MMD {len(data)} B (original {orig_size} B, sector allocation {alloc} B): "
          + ("fits in place" if len(data) <= orig_size else "needs relocation (larger than the original file)"))
    print(f"  preview: {nf} faces -> {out / 'preview'}")
    for p in problems:
        print("  PROBLEM: " + p)
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
