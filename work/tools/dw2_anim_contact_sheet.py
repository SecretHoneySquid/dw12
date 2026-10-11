# Render three frames of every available DW2 animation to help identify matching emotes.
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw2_model as D  # noqa: E402
import render_preview as R  # noqa: E402
import tim as T  # noqa: E402


def font_digit(img, x, y, digit):
    rows = {
        "0": ("111", "101", "101", "101", "111"),
        "1": ("010", "110", "010", "010", "111"),
        "2": ("111", "001", "111", "100", "111"),
        "3": ("111", "001", "111", "001", "111"),
        "4": ("101", "101", "111", "001", "001"),
        "5": ("111", "100", "111", "001", "111"),
        "6": ("111", "100", "111", "101", "111"),
        "7": ("111", "001", "010", "010", "010"),
        "8": ("111", "101", "111", "101", "111"),
        "9": ("111", "101", "111", "001", "111"),
    }[digit]
    for dy, row in enumerate(rows):
        for dx, bit in enumerate(row):
            if bit == "1":
                img[y + dy][x + dx] = (255, 255, 255)


def make_textures(model):
    width, height = model.tim.width_px, model.tim.height
    indices = model.tim.indices()
    cluts = {p["clut"] for bone in model.bones for p in bone["quads"] + bone["tris"]}
    textures = {}
    for clut in cluts:
        palette = model.palette(clut)
        pixels = [[palette[indices[y * width + x]] for x in range(width)] for y in range(height)]
        textures[f"clut{clut:04x}"] = (width, height, pixels)
    return textures


def pose_image(model, af, keys, textures):
    mats = D.world_matrices(model, af, keys)
    verts, faces, vts = [], [], []
    width, height = model.tim.width_px, model.tim.height
    for bone, (rotation, translation) in zip(model.bones, mats):
        for v in bone["verts"]:
            x, y, z = [a + b for a, b in zip(D.mat_vec(rotation, v), translation)]
            verts.append((x, -y, -z))
        base = len(verts) - len(bone["verts"])
        for prim in bone["quads"] + bone["tris"]:
            corners = []
            for vi, (u, v) in zip(prim["v"], prim["uv"]):
                corners.append((base + vi, len(vts)))
                vts.append(((u + 0.5) / width, 1 - (v + 0.5) / height))
            if len(corners) == 4:
                corners = [corners[0], corners[1], corners[3], corners[2]]
                faces.extend((f"clut{prim['clut']:04x}", corners[a], corners[b], corners[c])
                             for a, b, c in ((0, 1, 2), (0, 2, 3)))
            else:
                faces.append((f"clut{prim['clut']:04x}", *corners))
    return R.render_view(verts, vts, faces, textures, 0.0)


def main():
    if len(sys.argv) != 4:
        sys.exit("usage: dw2_anim_contact_sheet.py <extracted dir> <Digimon id> <out.png>")
    xdir, did, out = Path(sys.argv[1]), int(sys.argv[2], 0), Path(sys.argv[3])
    row = next(r for r in D.load_index(xdir) if r[0] == did)
    model = D.Model((xdir / f"{row[2]:03X}.bin").read_bytes())
    files, anim_files, textures = row[3], {}, None
    R.SIZE = 64
    cell_w, cell_h, columns = 3 * R.SIZE, R.SIZE, 10
    sheet = [[(30, 30, 38)] * (cell_w * columns) for _ in range(cell_h * 11)]
    present = []
    for anim_id in range(110):
        file_id = files[anim_id // 10] if anim_id // 10 < len(files) else 0
        if not file_id:
            continue
        if file_id not in anim_files:
            anim_files[file_id] = D.AnimFile((xdir / f"{file_id:03X}.bin").read_bytes(), model.n)
        af = anim_files[file_id]
        local_id = anim_id % 10
        if local_id >= len(af.anims) or af.anims[local_id] is None:
            continue
        if textures is None:
            textures = make_textures(model)
        frames = af.frames(local_id)
        if not frames:
            continue
        present.append(anim_id)
        sample = sorted({0, (len(frames) - 1) // 2, len(frames) - 1})
        images = [pose_image(model, af, frames[i], textures) for i in sample]
        while len(images) < 3:
            images.append(images[-1])
        x0, y0 = (anim_id % columns) * cell_w, (anim_id // columns) * cell_h
        for frame_no, image in enumerate(images):
            for y, pixels in enumerate(image):
                sheet[y0 + y][x0 + frame_no * R.SIZE:x0 + (frame_no + 1) * R.SIZE] = pixels
        for i, digit in enumerate(f"{anim_id:03d}"):
            font_digit(sheet, x0 + 2 + i * 4, y0 + 2, digit)
    out.parent.mkdir(parents=True, exist_ok=True)
    T.write_png(out, cell_w * columns, cell_h * 11, sheet)
    print(f"{row[1]} id {did:#x}: {len(present)}/110 clips rendered; ids={present}")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
