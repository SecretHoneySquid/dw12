# Real cracks (Great Canyon screen 38's fissure, cracks.py) running out from a crater's rim, kept off the crater.
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np  # noqa: E402
import common as C  # noqa: E402
import cracks as K  # noqa: E402


def rim_cracks(img, cam, R, angles, scales, start=1.08, keep_in=1.02, seed=3, marks=None, **kw):
    """img with fissures starting at start * R from the centre, running outwards at the given angles (degrees).
    marks (a list): gets the pixels the fissures change (0..1, as stage 1's "changed"), for hd_looks.py."""
    H, W = img.shape[:2]
    lng = K.Decal("long38")
    rng = np.random.default_rng(seed)
    parts = []
    c0 = np.array([C.CX, C.CZ])
    for k, (a, sc) in enumerate(zip(angles, scales)):
        ang = math.radians(a)
        u = np.array([math.cos(ang), math.sin(ang)])
        flip = k % 2 == 1
        ang_d, sp0 = (ang + math.pi, -lng.span[1]) if flip else (ang, lng.span[0])
        st = c0 + u * R * start
        centre = st - u * sp0 * sc
        parts.append(lng.warp(cam, H, W, centre, ang_d, sc, mirror=bool(rng.random() < 0.5)))
    rel, gap = K.combine(parts)
    keep = C.smoothstep(R * keep_in, R * (keep_in + 0.1), C.ground_radius(cam, H, W))
    if marks is not None:
        marks.append(np.clip(np.maximum(gap * keep * 2, np.abs(rel - 1) * keep * 8), 0, 1))
    return K.apply(img, 1 + (rel - 1) * keep, gap * keep, **kw)
