# Renders a built species' animation slots and frames files as contact sheets (and an optional GIF) on a checker floor at y = 0, parts under the floor drawn red, root motion included, one fixed camera per view.
#   python -P -E anim_sheet.py <species dir> <out.png> CLIP [CLIP ...] [--every N | --ticks T,...] [--views YAW:PITCH,...]
#                              [--size PX] [--encode SLOT] [--gif out.gif] [--gif-size PX]
# (--ticks: these ticks of each clip, -1 its last; a single tick lays the clips out side by side, one row per view)
# CLIP: [label=]0x09 (a slot of the species dir's MMD, played as the game plays it: a one-shot to its end, a loop once)
# or [label=]path/to/x.frames.json (dw1_new_species.py --slot-frames format). --encode SLOT puts each frames file
# through the builder's own encoder first (dw1_new_species.slot_frames_blob against the template's slot SLOT: its
# sound cues, the file's root track), so the sheet shows what the game would play, and prints its size and the
# largest error. Rows: one per clip and view; columns every N ticks (the last tick always shown). Orthographic views:
# yaw 0 sees his front, 90 his +x side; pitch from above. numpy + PIL.
import json
import math
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dw1_anim as A  # noqa: E402
import dw1_mmd as M  # noqa: E402
import tim as T  # noqa: E402

BG = (40, 42, 50)
FLOOR = (np.array([92, 98, 84]), np.array([78, 84, 70]))


def rotm(rx, ry, rz):
    return np.array(M.rot_matrix(rx, ry, rz), float)


class Model:
    def __init__(self, d):
        d = Path(d)
        self.meta = meta = json.loads(next(d.glob("*.json")).read_text())
        self.stem, self.n = meta["stem"], meta["bone_count"]
        self.skel = [tuple(x) for x in meta["skeleton"]]
        self.mmd = M.Mmd.parse((d / f"{self.stem}.MMD").read_bytes())
        tim, _ = T.Tim.parse((d / f"{self.stem}.TIM").read_bytes(), 0)
        idx = np.frombuffer(tim.indices(), np.uint8).reshape(tim.height, tim.width_px)
        self.tw, self.th = tim.width_px, tim.height
        self.obj_bone = {o: b for b, (o, _) in enumerate(self.skel) if o >= 0}
        self.verts, self.tris, rows = [], [], set()
        for oi, o in enumerate(self.mmd.tmd.objects):
            self.verts.append(np.array([struct.unpack_from("<3h", self.mmd.tmd.vpool, (o["v_index"] + j) * 8)
                                        for j in range(o["nv"])], float))
            for p in M.decode_prims(o["prims"]):
                row = (p["cba"] - 0x7A00) >> 6
                rows.add(row)
                v, uv = p["verts"], p["uvs"]
                tris = [(0, 1, 2), (1, 3, 2)] if len(v) == 4 else [(0, 1, 2)]
                self.tris += [(oi, [v[i] for i in k], np.array([uv[i] for i in k], float), row) for k in tris]
        self.tex = {row: np.array([c[:3] for c in tim.palette(row)], np.uint8)[idx] for row in rows}

    def world(self, pose, root):
        """pose: per bone 1..n-1 (rot3, loc3); root: bone 0's offset. Mesh vertices per object, in model space."""
        R, Tt = [None] * self.n, [None] * self.n
        R[0], Tt[0] = np.eye(3), np.zeros(3)

        def calc(b):
            if R[b] is None:
                rot, loc = pose[b - 1]
                r, t = rotm(*rot), np.asarray(loc, float)
                p = self.skel[b][1]
                if p >= 0:
                    pr, pt = calc(p)
                    r, t = pr @ r, pr @ t + pt
                R[b], Tt[b] = r, t
            return R[b], Tt[b]
        for b in range(self.n):
            calc(b)
        return [vs @ R[self.obj_bone[oi]].T + Tt[self.obj_bone[oi]] + np.asarray(root, float)
                for oi, vs in enumerate(self.verts)]


def view(yaw, pitch):
    t, f = math.radians(yaw), math.radians(pitch)
    ry = np.array([[math.cos(t), 0, math.sin(t)], [0, 1, 0], [-math.sin(t), 0, math.cos(t)]])
    rx = np.array([[1, 0, 0], [0, math.cos(f), -math.sin(f)], [0, math.sin(f), math.cos(f)]])
    return rx @ ry


def render(model, wv, V, cam, size):
    """Orthographic z-buffer render: screen x / y = the view's x / y (y down), depth = its z (smaller is nearer)."""
    k, cx, cy = cam
    W = H = size
    img = np.empty((H, W, 3), np.uint8)
    img[:] = BG
    zb = np.full((H, W), np.inf)
    L = np.array([-0.4, -0.8, -0.45]) / np.linalg.norm([-0.4, -0.8, -0.45])
    sv = [v @ V.T for v in wv]
    for oi, vi, uv, row in model.tris:
        p, wp = sv[oi][vi], wv[oi][vi]
        x, y, z = (p[:, 0] - cx) * k + W / 2, (p[:, 1] - cy) * k + H / 2, p[:, 2]
        area = (x[1] - x[0]) * (y[2] - y[0]) - (x[2] - x[0]) * (y[1] - y[0])
        if abs(area) < 1e-9:
            continue
        x0, x1, y0, y1 = max(0, int(x.min())), min(W - 1, int(x.max()) + 1), max(0, int(y.min())), min(H - 1, int(y.max()) + 1)
        if x0 > x1 or y0 > y1:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
        w0 = ((x[1] - gx) * (y[2] - gy) - (x[2] - gx) * (y[1] - gy)) / area
        w1 = ((x[2] - gx) * (y[0] - gy) - (x[0] - gx) * (y[2] - gy)) / area
        w2 = 1 - w0 - w1
        zz = w0 * z[0] + w1 * z[1] + w2 * z[2]
        sub = zb[y0:y1 + 1, x0:x1 + 1]
        m = (w0 >= -1e-6) & (w1 >= -1e-6) & (w2 >= -1e-6) & (zz < sub)
        if not m.any():
            continue
        u = (w0 * uv[0, 0] + w1 * uv[1, 0] + w2 * uv[2, 0]).astype(int).clip(0, model.tw - 1)
        v = (w0 * uv[0, 1] + w1 * uv[1, 1] + w2 * uv[2, 1]).astype(int).clip(0, model.th - 1)
        n = np.cross(wp[1] - wp[0], wp[2] - wp[0])
        shade = 0.6 + 0.4 * abs(n @ L) / (np.linalg.norm(n) or 1)
        sub[m] = zz[m]
        img[y0:y1 + 1, x0:x1 + 1][m] = (model.tex[row][v, u] * shade)[m].astype(np.uint8)
    if abs(V[2][1]) > 1e-6:   # the floor (y = 0, 100-unit squares) in front of whatever is under it
        px, py = np.meshgrid(np.arange(W) + 0.5, np.arange(H) + 0.5)
        sx, sy = (px - W / 2) / k + cx, (py - H / 2) / k + cy
        d = -(V[0][1] * sx + V[1][1] * sy) / V[2][1]
        P = np.stack([sx, sy, d], -1) @ V
        inside = (np.abs(P[..., 0]) < 1000) & (np.abs(P[..., 2]) < 1000)
        chk = ((np.floor(P[..., 0] / 100) + np.floor(P[..., 2] / 100)) % 2).astype(bool)
        fl = np.where(chk[..., None], FLOOR[0], FLOOR[1]).astype(np.uint8)
        hit = np.isfinite(zb)
        below = hit & inside & (zb > d)
        show = inside & ~hit
        img[show] = fl[show]
        img[below] = (0.45 * fl[below] + 0.55 * np.array([230, 40, 40])).astype(np.uint8)
    return Image.fromarray(img)


def fit(meshes, V, size, margin=12):
    pts = np.concatenate([np.concatenate(m) @ V.T for m in meshes])
    k = (size - 2 * margin) / max(1.0, np.ptp(pts[:, 0]), np.ptp(pts[:, 1]))
    return k, (pts[:, 0].max() + pts[:, 0].min()) / 2, (pts[:, 1].max() + pts[:, 1].min()) / 2


def slot_clip(model, slot):
    blob = model.mmd.anim.anims[model.mmd.anim.table[slot]]
    fc = int.from_bytes(blob[:2], "little") & 0x7FFF
    sim = A.play(blob, model.n, ticks=fc, keep_root=True)
    return [([(v[3:6], v[6:9]) for v in fr[1:]], fr[0][6:9]) for fr in sim]


def frames_clip(model, path, encode=None):
    spec = json.loads(Path(path).read_text(encoding="utf-8"))
    if encode is None:
        roots = spec.get("root") or [[0.0] * 6] * len(spec["frames"])
        return [([(b[0:3], b[3:6]) for b in fr], rt[3:6]) for fr, rt in zip(spec["frames"], roots)]
    import dw1_new_species as NS   # the builder's own encoder, against the template's slot
    t = model.meta["template"]
    repo = Path(__file__).resolve().parents[2]
    # the type tables from the read-only decomp (work/dw1's sources are patched while a disc builds), the retail MMD
    # from work/dw1's disc files
    stem, nb, _ = M.load_types(repo / "games/dw1")[t]
    tm = M.Mmd.parse(M.mmd_path(repo / "work/dw1/disks/us", t, stem).read_bytes())
    tblob = tm.anim.anims[tm.anim.table[encode]]
    ta = M.decode_anim(tblob, nb)
    blob, frames = NS.slot_frames_blob(path, model.n, [list(x) for x in model.skel], ta, ta["head"] & 0x7FFF)
    err = A.max_error(blob, frames, model.n)
    ops = [(o[0], o[1] & 0xFFF, hex(o[2])) for o in M.decode_anim(blob, model.n)["ops"] if o[0] == "sound"]
    print(f"{Path(path).name}: encoded over {stem}'s slot {encode:#04x}: {len(blob)} B, {len(frames)} frames, "
          f"max error {err}, sounds {ops}")
    sim = A.play(blob, model.n, ticks=len(frames), keep_root=True)
    return [([(v[3:6], v[6:9]) for v in fr[1:]], fr[0][6:9]) for fr in sim]


def main():
    a = sys.argv[1:]
    opt = {}
    for key in ("--every", "--ticks", "--views", "--size", "--encode", "--gif", "--gif-size"):
        if key in a:
            i = a.index(key)
            opt[key] = a[i + 1]
            del a[i:i + 2]
    if len(a) < 3:
        sys.exit(__doc__ or "usage: anim_sheet.py <species dir> <out.png> CLIP [CLIP ...] [options]")
    model, out = Model(a[0]), a[1]
    every, size = int(opt.get("--every", 3)), int(opt.get("--size", 150))
    views = [tuple(float(x) for x in v.split(":")) for v in opt.get("--views", "35:30,90:8").split(",")]
    encode = int(opt["--encode"], 0) if "--encode" in opt else None
    clips = []
    for c in a[2:]:
        label, _, src = c.rpartition("=")
        clip = slot_clip(model, int(src, 0)) if src.startswith("0x") else frames_clip(model, src, encode)
        clips.append((label or Path(src).name.replace(".frames.json", ""), clip))
    meshes = [[model.world(p, r) for p, r in clip] for _, clip in clips]
    cams = [fit([m for ms in meshes for m in ms], view(*v), size) for v in views]   # one camera per view for all clips
    def picks_of(clip):
        if "--ticks" in opt:
            return [len(clip) + t if t < 0 else min(t, len(clip) - 1) for t in map(int, opt["--ticks"].split(","))]
        p = list(range(0, len(clip), every))
        return p + ([len(clip) - 1] if p[-1] != len(clip) - 1 else [])
    head = 13
    side_by_side = "--ticks" in opt and len(opt["--ticks"].split(",")) == 1
    cols = len(clips) if side_by_side else max(len(picks_of(c)) for _, c in clips)
    rows = len(views) if side_by_side else len(clips) * len(views)
    sheet = Image.new("RGB", (size * cols, (size + head) * rows), (20, 20, 24))
    dr = ImageDraw.Draw(sheet)
    for ci, ((label, clip), ms) in enumerate(zip(clips, meshes)):
        for vi, v in enumerate(views):
            for i, t in enumerate(picks_of(clip)):
                x, y = (ci, vi) if side_by_side else (i, ci * len(views) + vi)
                x, y = x * size, y * (size + head)
                sheet.paste(render(model, ms[t], view(*v), cams[vi], size), (x, y + head))
                dr.text((x + 3, y + 1), (f"{label}  " if i == 0 else "") + f"f{t}", fill=(255, 220, 120))
    sheet.save(out, optimize=True)
    print(f"{out}: {len(clips)} clips x {len(views)} views, {cols} columns")
    if "--gif" in opt:   # all clips side by side in the first view, 20 frames a second, each holding its last frame
        gs = int(opt.get("--gif-size", 160))
        cam = fit([m for ms in meshes for m in ms], view(*views[0]), gs)
        n = max(len(c) for _, c in clips)
        pics = []
        for t in range(n + 10):
            frame = Image.new("RGB", (gs * len(clips), gs + head), (20, 20, 24))
            d2 = ImageDraw.Draw(frame)
            for ci, ((label, clip), ms) in enumerate(zip(clips, meshes)):
                k = min(t, len(clip) - 1)
                frame.paste(render(model, ms[k], view(*views[0]), cam, gs), (ci * gs, head))
                d2.text((ci * gs + 3, 1), f"{label} f{k}", fill=(255, 220, 120))
            pics.append(frame)
        pics[0].save(opt["--gif"], save_all=True, append_images=pics[1:], duration=50, loop=0, optimize=True)
        print(f"{opt['--gif']}: {len(pics)} frames")


if __name__ == "__main__":
    main()
