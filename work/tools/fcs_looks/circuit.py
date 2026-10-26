# Mt. Infinity's circuit-maze floor as a texture: the cube tops of MGEN screen 212 (the walk plane, y = 0, cubes of
# 800 x 800 world units on a grid of 800) are straightened through the screen's own camera into a top-down picture,
# despeckled, cut into tiles; the clean tiles become a glow mask (the bright green tracks) and an albedo, and a
# mosaic of them (random quarter turns) tiles the crater floor.
#   python -P -E work/tools/fcs_looks/circuit.py   (writes work/out/fcs_looks/cache/circuit_tiles.png, circuit_mosaic.png)
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402
from scipy import ndimage as ndi  # noqa: E402
import common as C  # noqa: E402

SRC = 212                         # MGEN screen 212 (C.screen_dir decodes it)
CUBE = 800
PPU = 0.4                         # texels per world unit in the straightened picture: 320 per cube
OFF = (8.0, -12.0)                # the cube grid's offset (world x, z) on this screen
# whole cube tops on the screen (column, row) with column x = c * 800, row z = r * 800 (the red teleporter left out)
TILES = [(0, 3), (1, 3), (2, 3), (-1, 2), (0, 2), (1, 2), (2, 2), (3, 2), (-1, 1), (0, 1), (1, 1), (2, 1), (3, 1),
         (4, 1), (0, 0), (1, 0), (2, 0), (3, 0), (0, -1), (1, -1), (2, -1)]


def tiles(trim=0):
    """The straightened cube tops: list of (rgb, ok) arrays, 320 x 320 (minus trim texels at each border)."""
    out = []
    n = int(CUBE * PPU)
    for c, r in TILES:
        x0, z0 = c * CUBE + OFF[0], r * CUBE + OFF[1]
        rgb, ok = C.rectify(C.screen_dir(SRC), x0, x0 + CUBE, z0, z0 + CUBE, PPU, median=3)
        if trim:
            rgb, ok = rgb[trim:n - trim, trim:n - trim], ok[trim:n - trim, trim:n - trim]
        out.append((rgb, ok))
    return out


def glow_mask(rgb, lo=0.42, hi=0.80):
    """0..1: the lit tracks (green over the dark board), the cube's own light falloff divided out."""
    g = rgb[..., 1] - 0.5 * (rgb[..., 0] + rgb[..., 2]) * 0.4
    g = np.clip(g, 0, None)
    top = ndi.maximum_filter(ndi.gaussian_filter(g, 2), 31)
    top = ndi.gaussian_filter(top, 12)
    m = np.clip(g / np.maximum(top, 20), 0, 1)
    return C.smoothstep(lo, hi, m)


def crispness(m):
    """How binary the glow mask is: the far cube tops (aliased, moire) come out grey and broken."""
    return float(np.mean(np.abs(m - 0.5)) * 2)


def mosaic(n=4, seed=11, trim=6, keep=12):
    """An n x n mosaic of the sharpest clean tiles (each a cube top, quarter-turned / flipped at random): (glow mask,
    rgb, world units a tile in the source), seamless. Cached in tmp/."""
    cache = C.TMP / f"mosaic3_{n}_{seed}_{trim}_{keep}.npz"
    if cache.exists():
        z = np.load(cache)
        return z["M"], z["A"], float(z["unit"])
    rng = np.random.default_rng(seed)
    ts = tiles(trim)
    good = [k for k, (rgb, ok) in enumerate(ts) if ok.mean() > 0.999]
    good = sorted(good, key=lambda k: -crispness(glow_mask(ts[k][0])))[:keep]
    size = ts[0][0].shape[0]
    M = np.zeros((n * size, n * size))
    A = np.zeros((n * size, n * size, 3))
    order = rng.permutation(np.repeat(good, (n * n) // len(good) + 1))[:n * n]
    for k, ti in enumerate(order):
        rgb = ts[ti][0]
        m = glow_mask(rgb)
        q = int(rng.integers(4))
        m, rgb = np.rot90(m, q), np.rot90(rgb, q)
        if rng.random() < 0.5:
            m, rgb = m[:, ::-1], rgb[:, ::-1]
        i, j = divmod(k, n)
        M[i * size:(i + 1) * size, j * size:(j + 1) * size] = m
        A[i * size:(i + 1) * size, j * size:(j + 1) * size] = rgb
    unit = CUBE - 2 * trim / PPU
    np.savez_compressed(cache, M=M, A=A, unit=unit)
    return M, A, unit


if __name__ == "__main__":
    ts = tiles()
    size = ts[0][0].shape[0]
    cols = 7
    rows = (len(ts) + cols - 1) // cols
    sheet = np.zeros((rows * (size + 4), cols * (size + 4), 3))
    for k, (rgb, ok) in enumerate(ts):
        i, j = divmod(k, cols)
        sheet[i * (size + 4):i * (size + 4) + size, j * (size + 4):j * (size + 4) + size] = rgb * ok[..., None]
    Image.fromarray(sheet.clip(0, 255).astype(np.uint8)).save(C.TMP / "circuit_tiles.png")
    M, A, unit = mosaic()
    Image.fromarray((M * 255).astype(np.uint8)).save(C.TMP / "circuit_mosaic.png")
    print("tile", size, "texels;", unit, "world units a tile; good:", sum(ok.mean() > 0.999 for _, ok in ts))
