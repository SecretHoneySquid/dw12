# Render a skinned binary glTF (a model the user supplies; parsed only, never run) with full skinning, at rest (front / side / 3/4) or as a strip of one clip's frames, into a PNG; prints the clips and the pose's height / lowest point.
#   python -P -E glb_pose_views.py <model.glb> <out.png> [--clip NAME --frames N] [--yaw DEG]
# Views use render_preview.render_view (z-buffer, nearest texel); the outline shell (MTR_line01) is dropped as by the
# builders (glb_skin.skinned_mesh). glTF axes as they are (y up, the model's front towards +z).
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import glb_skin as S  # noqa: E402
import render_preview as R  # noqa: E402
import tim as T  # noqa: E402


def posed(g, mesh, over=None):
    """Skinned vertex positions: sum of weight x (joint global @ inverse bind) applied to each vertex."""
    gl = g.globals(over)
    p = np.c_[mesh["pos"], np.ones(len(mesh["pos"]))]
    out = np.zeros((len(p), 3))
    for k in range(mesh["joints"].shape[1]):
        for j in np.unique(mesh["joints"][:, k]):
            sel = mesh["joints"][:, k] == j
            m = gl[int(j)] @ mesh["ibm"][int(j)]
            out[sel] += mesh["weights"][sel, k:k + 1] * (p[sel] @ m.T)[:, :3]
    return out


def main():
    a = sys.argv[1:]
    if len(a) < 2:
        sys.exit("".join(open(__file__).readlines()[1:2]))
    g = S.Glb(a[0])
    mesh = S.skinned_mesh(g)
    img = g.js["images"][g.js["textures"][0]["source"]]
    import io
    tex = Image.open(io.BytesIO(g.view(img["bufferView"]))).convert("RGB")
    tw, th = tex.size
    rows = [[tex.getpixel((x, y)) for x in range(tw)] for y in range(th)]
    texd = {"m": (tw, th, rows)}
    vts = [(float(u), 1.0 - float(v)) for u, v in mesh["uv"]]   # render_view reads v upwards (OBJ)
    faces = [("m", (int(t[0]), int(t[0])), (int(t[1]), int(t[1])), (int(t[2]), int(t[2]))) for t in mesh["tris"]]
    yaw = math.radians(float(a[a.index("--yaw") + 1])) if "--yaw" in a else 0.0
    clips = g.clips()
    for c in clips:
        print(f"clip {c['name']}: {c['duration']:.3f} s")
    rest = posed(g, mesh)
    print(f"rest: height {np.ptp(rest[:, 1]):.2f}, width {np.ptp(rest[:, 0]):.2f}, depth {np.ptp(rest[:, 2]):.2f}, "
          f"lowest y {rest[:, 1].min():.2f} (model units)")
    if "--clip" in a:
        clip = next(c for c in clips if c["name"].endswith(a[a.index("--clip") + 1]))
        n = int(a[a.index("--frames") + 1]) if "--frames" in a else 6
        times = [clip["duration"] * i / n for i in range(n)]   # one loop, the end frame (= the first) left out
        frames = [posed(g, mesh, S.Glb.sample(clip, t)) for t in times]
        # the same scale for every frame (a box around all of them, the ground included), so moves and bounces show
        allv = np.vstack(frames + [np.zeros((1, 3))])
        pad = 0.1 * np.ptp(allv, 0).max()
        box = [allv.min(0) - pad, allv.max(0) + pad]
        views = [R.render_view([tuple(p) for p in np.vstack([v] + box)], vts, faces, texd, yaw + math.pi / 4)
                 for v in frames]
        print(f"{clip['name']}: frames at {[round(t, 2) for t in times]} s, height "
              f"{[round(float(np.ptp(v[:, 1])), 3) for v in frames]}, lowest y {[round(float(v[:, 1].min()), 3) for v in frames]}")
    else:
        views = [R.render_view([tuple(p) for p in rest], vts, faces, texd, yaw + k) for k in (0.0, math.pi / 2, math.pi * 3 / 4)]
    out = [sum((v[y] for v in views), []) for y in range(R.SIZE)]
    T.write_png(a[1], R.SIZE * len(views), R.SIZE, out)
    print(f"{len(faces)} triangles, {len(views)} views -> {a[1]}")


if __name__ == "__main__":
    main()
