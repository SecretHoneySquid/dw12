# Animated GIF of a built species' animation slots, to look at them without the game or a save (2026-11-18, the
# user: "an easy way for you to just show me a gif of the walking animation ... right here in vscode").
# A RENDER of the build files in work/out/species (not game footage): each slot played as the game plays it
# (dw1_anim.play: one tick per game frame, 20 a second, as main.c's VSync(3); the slot's own root track moves the body,
# as applyRootMomentum moves the entity), loops for several cycles, one-shots held a moment at their end. The camera
# follows the body over a checker floor fixed to the world (100-unit squares, a patch around the body), so feet that slide show against it;
# parts under the floor are drawn red. Panels: a view from above at 3/4 (like the field camera) and a side view.
#   py -3.11 -P -E work/tools/anim_gif.py STEM CLIP [CLIP ...] [-o out.gif] [--cycles N] [--size PX]
#                                         [--views YAW:PITCH,...] [--species-dir DIR] [--compare DIR]
# --compare DIR plays every clip twice side by side: "before" from DIR/<STEM> (a backup of the build) and "now";
# --tags "BEFORE|AFTER" names the two (no file dates then), e.g. "before: 11-20 19:25 build|after: new, render only".
# --grid N: one view per clip, N clips a row (many slots in one GIF); --title TEXT goes in front of the caption;
# --fit each zooms every panel on its own clip.
# --focus BONE[:R] (or mouth[:R] / jaw[:R]: the jaw's head / the jaw from the build JSON's "mouth" record) follows that bone's part of the
# model (it and the bones under it, e.g. the head with its jaw) and zooms on it, R times its size across (default 1.6):
# a close-up of the mouth.
# Loops repeat to the GIF's length (the longest loop's --cycles passes), so loops of different lengths keep moving.
# CLIP: a name (idle, walk, slow, run, sleep, bidle, bwalk_low, bwalk, block, hit_front, hit_back, victory, faint,
# getup), a slot (0x02), or path.frames.json@0x02 (a frames file put through the builder's encoder against the
# template's slot, as anim_sheet.py --encode); [label=] in front names it. Several clips play side by side.
# A sequence "0x2b+0x2c" (slots or names joined by +) plays the slots one after the other in one panel, each from
# where the one before left the body (the root's travel carries on, as the entity's position does): a faint, then
# its get-up (agent T, 2026-11-19).
# Default output: work/out/gifs/<STEM>_<clips>.gif. numpy + PIL (py -3.11).
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import anim_eyes as EY  # noqa: E402   (the eyes G15 copies over the face: sleep 0x09, faint 0x2B)
import anim_sheet as S  # noqa: E402
import dw1_anim as A  # noqa: E402
import dw1_mmd as M  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
NAMES = {"idle": 0x00, "walk": 0x02, "slow": 0x03, "run": 0x04, "sleep": 0x09, "praise": 0x0B, "bidle": 0x21,
         "stun": 0x22, "bwalk_low": 0x23, "bwalk": 0x24, "block": 0x25, "hit_front": 0x28, "hit_back": 0x29,
         "victory": 0x2A, "faint": 0x2B, "getup": 0x2C}
FLOOR = (np.array([104, 112, 94]), np.array([72, 78, 64]))
BG = (40, 42, 50)
HOLD = 12   # ticks a one-shot holds its last frame before the GIF starts over


def blob_clip(model, blob, ticks):
    """Per tick (pose, root) as the game plays the blob for up to `ticks` ticks (a loop goes on, a one-shot ends) and
    whether it loops; a one-shot gets HOLD ticks of its last frame. A tuple of blobs (a sequence): one after the
    other, each one's root track carried on from where the one before ended; a one-shot."""
    if isinstance(blob, tuple):
        clip, off = [], np.zeros(3)
        for b in blob:
            fb = int.from_bytes(b[:2], "little") & 0x7FFF
            sim = A.play(b, model.n, ticks=fb, keep_root=True)
            clip += [([(v[3:6], v[6:9]) for v in fr[1:]], off + np.asarray(fr[0][6:9], float)) for fr in sim]
            off = np.asarray(clip[-1][1], float)
        return clip + [clip[-1]] * HOLD, False, len(clip)
    fc = int.from_bytes(blob[:2], "little") & 0x7FFF
    sim = A.play(blob, model.n, ticks=max(ticks, fc + 1), keep_root=True)
    clip = [([(v[3:6], v[6:9]) for v in fr[1:]], fr[0][6:9]) for fr in sim]
    loops = len(sim) > fc
    return (clip[:ticks] if loops else clip + [clip[-1]] * HOLD), loops, fc


def seq_at(blob, t):
    """(the blob playing on tick t, its own tick) of a sequence (a tuple of blobs); a blob: (blob, t)."""
    if not isinstance(blob, tuple):
        return blob, t
    for i, b in enumerate(blob):
        fb = int.from_bytes(b[:2], "little") & 0x7FFF
        if t < fb or i == len(blob) - 1:
            return b, t
        t -= fb


def frames_blob(model, path, slot):
    import dw1_new_species as NS   # the builder's own encoder, against the template's slot
    stem, nb, _ = M.load_types(ROOT / "games/dw1")[model.meta["template"]]
    tm = M.Mmd.parse(M.mmd_path(ROOT / "work/dw1/disks/us", model.meta["template"], stem).read_bytes())
    ta = M.decode_anim(tm.anim.anims[tm.anim.table[slot]], nb)
    # the build's mouth record (species.json "mouth"): the jaw moves as a rebuild would move it (species_mouth.py)
    blob, _ = NS.slot_frames_blob(path, model.n, [list(x) for x in model.skel], ta, ta["head"] & 0x7FFF,
                                  mouth=model.meta.get("mouth"), slot=slot)
    return blob


def render(model, wv, V, cam, size, at=(0.0, 0.0), reach=700.0):
    """anim_sheet.render with the floor as a patch of radius `reach` around `at` (x, z: it goes along with the camera, the
    squares stay where they are in the world; anim_sheet's fixed 2000-unit square is left behind by a walk) and lines
    between the squares, so a foot sliding over them shows."""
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
        x0, x1 = max(0, int(x.min())), min(W - 1, int(x.max()) + 1)
        y0, y1 = max(0, int(y.min())), min(H - 1, int(y.max()) + 1)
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
    if abs(V[2][1]) > 1e-6:
        px, py = np.meshgrid(np.arange(W) + 0.5, np.arange(H) + 0.5)
        sx, sy = (px - W / 2) / k + cx, (py - H / 2) / k + cy
        d = -(V[0][1] * sx + V[1][1] * sy) / V[2][1]
        P = np.stack([sx, sy, d], -1) @ V
        chk = ((np.floor(P[..., 0] / 100) + np.floor(P[..., 2] / 100)) % 2).astype(bool)
        fl = np.where(chk[..., None], FLOOR[0], FLOOR[1]).astype(np.uint8)
        line = (np.abs(P[..., 0] / 100 - np.round(P[..., 0] / 100)) < 0.04) | \
               (np.abs(P[..., 2] / 100 - np.round(P[..., 2] / 100)) < 0.04)
        fl[line] = (fl[line] * 0.55).astype(np.uint8)
        near = np.hypot(P[..., 0] - at[0], P[..., 2] - at[1]) < reach
        hit = np.isfinite(zb)
        below = hit & (zb > d) & near
        show = ~hit & near
        img[show] = fl[show]
        img[below] = (0.45 * fl[below] + 0.55 * np.array([230, 40, 40])).astype(np.uint8)
    return Image.fromarray(img)


def smooth(path, win):
    """The camera's target: the root averaged over a cycle, so the sway of a step doesn't shake the picture."""
    p = np.asarray(path, float)
    if win < 2:
        return p
    out = np.empty_like(p)
    for i in range(len(p)):
        a, b = max(0, i - win // 2), min(len(p), i + win // 2 + 1)
        out[i] = p[a:b].mean(0)
    return out


def main():
    a = sys.argv[1:]
    opt = {}
    for key in ("-o", "--cycles", "--size", "--views", "--species-dir", "--compare", "--grid", "--title", "--fit",
                "--focus", "--tags"):
        if key in a:
            i = a.index(key)
            opt[key] = a[i + 1]
            del a[i:i + 2]
    if len(a) < 2:
        sys.exit("usage: anim_gif.py STEM CLIP [CLIP ...] [-o out.gif] [--cycles N] [--size PX] [--views Y:P,...] "
                 "[--species-dir DIR] [--compare DIR]")
    stem = a[0].upper()
    d = Path(opt.get("--species-dir", ROOT / "work/out/species")) / stem
    cycles, size = int(opt.get("--cycles", 3)), int(opt.get("--size", 240))
    views = [tuple(float(x) for x in v.split(":")) for v in opt.get("--views", "35:32,90:14").split(",")]
    cols = int(opt.get("--grid", 0))   # --grid N: one view (the first), N panels a row
    if cols:
        views = views[:1]
    # --compare DIR: every clip twice, "before" from DIR/<STEM> (e.g. a backup of the build) and "now" from the build
    dirs = [("before ", Path(opt["--compare"]) / stem), ("now ", d)] if "--compare" in opt else [("", d)]
    # --tags "BEFORE|AFTER" (agent Y, 2026-11-20): the two panels' tags in place of "before" / "now" and the files'
    # dates, e.g. "before: 11-20 19:25 build|after: new, render only" (a backup's file dates are not its build's)
    tags = opt["--tags"].split("|") if "--tags" in opt else None
    if tags and "--compare" in opt:
        dirs = [(tags[0] + "  ", dirs[0][1]), (tags[1] + "  ", dirs[1][1])]
    models = {str(dd): S.Model(dd) for _, dd in dirs}
    when = {str(dd): time.strftime("%m-%d %H:%M", time.localtime((dd / f"{stem}.MMD").stat().st_mtime))
            for _, dd in dirs}
    specs = []   # (label, model key, blob)
    for c in a[1:]:
        label, _, src = c.rpartition("=")
        for tag, dd in dirs:
            model = models[str(dd)]
            if ".frames.json" in src:
                path, _, slot = src.partition("@")
                if not slot:
                    sys.exit(f"{c}: give the template slot to encode against, e.g. {path}@0x02")
                blob, lab = frames_blob(model, path, int(slot, 0)), label or Path(path).name.replace(".frames.json", "")
            elif "+" in src:   # a sequence: the slots one after the other
                seq = [NAMES[x] if x in NAMES else int(x, 0) for x in src.split("+")]
                blob = tuple(model.mmd.anim.anims[model.mmd.anim.table[s_]] for s_ in seq)
                lab = label or "+".join(f"{s_:#04x}" for s_ in seq) + " " + "+".join(
                    next((k for k, v in NAMES.items() if v == s_), "") for s_ in seq)
            else:
                slot = NAMES[src] if src in NAMES else int(src, 0)
                blob = model.mmd.anim.anims[model.mmd.anim.table[slot]]
                lab = label or f"{slot:#04x} {next((k for k, v in NAMES.items() if v == slot), '')}".strip()
            specs.append((f"{tag}{lab}" + ("" if tags else f" ({when[str(dd)]})"), str(dd), blob))
    # the GIF's length: the longest loop's `cycles` passes or the longest one-shot; every loop plays to that length
    n = 1
    for _, key, blob in specs:
        _, loops, fc = blob_clip(models[key], blob, 1)
        n = max(n, fc * cycles if loops else fc + HOLD)
    clips = []
    for label, key, blob in specs:
        clip, loops, fc = blob_clip(models[key], blob, n)
        clips.append((label, models[key], clip, loops, smooth([r for _, r in clip], fc)))
    # one zoom for every panel of a view: from the poses without their travel
    still = [[model.world(p, (0, 0, 0)) for p, _ in clip[::max(1, len(clip) // 24)]] for _, model, clip, *_ in clips]
    head, foot = 16, 14
    ext = np.concatenate([np.concatenate(objs) for ms in still for objs in ms])
    reach = 0.75 * max(np.ptp(ext[:, 0]), np.ptp(ext[:, 2]), 400.0)   # the floor patch: a bit past the feet
    per_row = cols or len(clips)
    rows = -(-len(clips) // per_row)
    W = size * len(views) * per_row
    # --fit each: every panel zoomed on its own clip (bigger pictures; sizes no longer comparable between panels)
    each = opt.get("--fit") == "each"
    focus = None
    if "--focus" in opt:   # a close-up: the camera on one bone's part of the model (and its sub-bones)
        fb, _, fz = opt["--focus"].partition(":")
        if fb in ("mouth", "jaw"):
            rec = next((m.meta["mouth"] for m in models.values() if m.meta.get("mouth")), None)
            if rec is None:
                sys.exit(f"--focus {fb}: no build here has a \"mouth\" record")
            fb = rec["ref"] if fb == "mouth" else rec["jaw"]
        fb, fz = int(str(fb), 0), float(fz or 1.6)
        focus = []
        for _, model, clip, *_ in clips:
            kids = {b: [c for c in range(model.n) if model.skel[c][1] == b] for b in range(model.n)}
            sub, todo = set(), [fb]
            while todo:
                b = todo.pop()
                sub.add(b)
                todo += kids[b]
            objs = [oi for oi in range(len(model.verts)) if model.obj_bone.get(oi) in sub]
            if not objs:
                sys.exit(f"--focus {fb}: no mesh on that bone or under it")
            cen = smooth([np.concatenate([model.world(p, r)[oi] for oi in objs]).mean(0) for p, r in clip], 5)
            parts = [[model.world(p, (0, 0, 0))[oi] for oi in objs] for p, _ in clip[::max(1, len(clip) // 24)]]
            focus.append((cen, parts))
    cams = [[(S.view(*v), S.fit(still[ci] if each else [m for ms in still for m in ms], S.view(*v), size,
                                margin=size // 8)[0]) for v in views] for ci in range(len(clips))]
    if focus:   # the zoom: the focused part's own size across (its largest over the clip), R times
        def zoom(V, clip_parts):
            ext = max([1.0] + [max(np.ptp(q[:, 0]), np.ptp(q[:, 1])) for parts in clip_parts for objs in parts
                               for q in [np.concatenate(objs) @ V.T]])
            return size / (fz * ext)
        cams = [[(S.view(*v), zoom(S.view(*v), [focus[ci][1]] if each else [f[1] for f in focus])) for v in views]
                for ci in range(len(clips))]
    frames = []
    for t in range(n):
        frame = Image.new("RGB", (W, head + rows * (size + foot)), (20, 20, 24))
        dr = ImageDraw.Draw(frame)
        dr.text((4, 2), (opt["--title"] + "  |  " if "--title" in opt else "") +
                f"RENDER of {stem} build files ({'builds' if tags else 'dates'} per panel), not game footage; 20 ticks/s "
                "as in game",
                fill=(255, 220, 120))
        for ci, (label, model, clip, loops, target) in enumerate(clips):
            k_t = min(t, len(clip) - 1)
            pose, root = clip[k_t]
            EY.paint(model, specs[ci][1], *seq_at(specs[ci][2], k_t))
            wv = model.world(pose, root)
            body = np.concatenate([m for m in model.world(pose, (0, 0, 0))])
            mid = np.array([0.0, (body[:, 1].max() + body[:, 1].min()) / 2, 0.0]) + target[k_t]
            if focus:
                mid = focus[ci][0][k_t]
            col, row = ci % per_row, ci // per_row
            y = head + row * (size + foot)
            for vi, (V, k) in enumerate(cams[ci]):
                c = mid @ V.T
                x = (col * len(views) + vi) * size
                frame.paste(render(model, wv, V, (k, c[0], c[1]), size, (mid[0], mid[2]), reach), (x, y))
                if vi == 0:
                    dr.text((x + 3, y + size + 1), f"{label}  t{k_t}" + ("" if loops else " (one-shot)"),
                            fill=(200, 230, 255))
            if col:
                dr.line([(col * len(views) * size, y), (col * len(views) * size, y + size)], fill=(20, 20, 24), width=3)
        frames.append(frame)
    names = "_".join(dict.fromkeys(l.split(" (")[0].replace("before ", "").replace("now ", "").split()[-1] for l, *_ in clips))
    if tags:
        names = "_".join(dict.fromkeys(s_[0].split()[-1] for s_ in specs))
    out = Path(opt.get("-o") or ROOT / "work/out/gifs" / f"{stem}_{names}{'_compare' if '--compare' in opt else ''}.gif")
    out.parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(out, save_all=True, append_images=frames[1:], duration=50, loop=0, optimize=True)
    print(f"{out}: {len(frames)} frames, {out.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
