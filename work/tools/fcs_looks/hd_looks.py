# HD pictures (4x) for File City South's five looks, made from clean sources instead of the looks' own 1x pictures: those are the base screen shrunk to 75 % (zoom_screen) and refitted to 256 colours with dithering (fit.py), and an upscale of them keeps the blur and the dither speckle (the user, 2026-10-28: "the market tiles look sharper").
#   python -P -E work/tools/fcs_looks/hd_looks.py prep <work dir> [looks...]                     (numpy, scipy, PIL)
#   (WSL, the GPU) work/tools/wsl_upscale.sh <model> <work dir>/src <work dir>/x4 --device cuda
#   python -P -E work/tools/fcs_looks/hd_looks.py compose <work dir> <extract dir> <out dir> [looks...]
# prep writes <work dir>/src: base.png (the base recipe's screen before the zoom, through palette 0) and
# look<n>.png (look n's day target, F.targets' t = 0: the stage's colours before the palette fit, no dither), and
# <work dir>/look<n>.npz (the stage's changed mask, the zoom's geometry). compose builds each look's 4x picture: the
# look's own colours from the upscaled target (blurred to its colour), the fine detail from the upscaled base shrunk
# by the same zoom (the shrink after the upscale, so the leaves keep their edges), the stage's new surfaces and the
# padding the zoom added (outpainted, not in the base) from the upscaled target alone; last, the local colour of the
# look's real 1x picture (<extract dir>/MAP16_FCSOUTH<n>.png, as the game draws it) put back (hd_upscale's
# low_difference), since the game recolours a tile from those texels (gpu_hd.c). Both upscales first get the main
# pack's grain step (the model smooths parts of the grass's grain away, tile by tile). The result is named as the extract
# so `hd_tiles.py pack <extract dir> <out dir> <pack> --scale 4` cuts it into the look's tiles. Game art: work/out only.
# The cracks a stage draws on the ground (its "marks"; stages 2-4 do not count them as changed) take the upscaled
# target as it is, inside a crisp outline (the user, 2026-11-10: "parts of the cracks are fuzzy and not sharp": the
# soft blend with the base's grass had smeared the thin fissures).
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make as MK  # noqa: E402
import common as C  # noqa: E402
import fit as F  # noqa: E402
import stages  # noqa: E402
import tower  # noqa: E402
import library  # noqa: E402

sys.path.insert(0, str(C.TOOLS))
import hd_upscale as U  # noqa: E402
import map_kitbash as K  # noqa: E402

S = 4                     # the pack's scale
DETAIL_SIGMA = 1.2 * S    # what counts as fine detail (4x pixels): about a 1x texel and a bit
NAMES = {0: "MAP16_FCSOUTH", 1: "MAP16_FCSOUTH1", 2: "MAP16_FCSOUTH2", 3: "MAP16_FCSOUTH3", 4: "MAP16_FCSOUTH4"}
NAMES |= {f"{n}L": f"MAP16_FCSOUTH{n or ''}L" for n in range(5)}   # the library's looks (2026-11-14): FCSOUTHL, FCSOUTH1L-4L


def look_recipe(n):
    return json.loads((C.ROOT / f"work/maps/fc_south_look{n}.json").read_text(encoding="utf-8"))


def prep(work, looks):
    src = work / "src"
    src.mkdir(parents=True, exist_ok=True)
    done_base = set()
    for n in looks:
        recipe = look_recipe(n)
        look = recipe["look"]
        zoom, tiles = look.get("zoom", 1.0), tuple(look["tiles"]) if "tiles" in look else None
        if recipe["extends"] not in done_base:   # the base before the zoom, through palette 0
            base = json.loads((C.ROOT / recipe["extends"]).read_text(encoding="utf-8"))
            screen, _, (W0, H0, px), _ = K.build(base)
            pal0 = F.palettes_rgb(screen["tfs"]["palettes"])[0]
            idx0 = np.frombuffer(bytes(px), np.uint8).reshape(H0, W0)
            Image.fromarray(pal0[idx0].astype(np.uint8)).save(src / "base.png")
            done_base.add(recipe["extends"])
        # the look's stage as make.py draws it (the base zoomed, the stage, the tower), its day target
        base_screen, (W, H, _), _, _ = MK.build_base(recipe["extends"], zoom, tiles)
        stage = look.get("stage", n)
        st = stages.STAGES[stage]()
        st, _ = tower.add(st, "work" if stage == 0 else "purple" if stage == 4 else "green")
        if look.get("library"):          # the library's looks: the manor (or its site), as make.py draws it
            st, _ = library.add(st, finished=stage > 0)
        pals = F.palettes_rgb(base_screen["tfs"]["palettes"])
        T = F.targets(st["rgb"], st["emissive"], st["changed"], st["idx"], pals, regrade=st.get("regrade"))
        Image.fromarray(np.clip(T[0] + 0.5, 0, 255).astype(np.uint8)).save(src / f"look{n}.png")
        # zoom_screen's own z (the projection distance rounds after the zoom), as build_base records it
        z = json.loads((C.FCS / "zoom.json").read_text(encoding="utf-8"))["zoom"]
        marks = st.get("marks", np.zeros_like(st["changed"]))
        np.savez_compressed(work / f"look{n}.npz", changed=np.clip(st["changed"], 0, 1).astype(np.float32),
                            marks=np.clip(marks, 0, 1).astype(np.float32), z=z, W=W, H=H, W0=W0, H0=H0)
        print(f"look {n}: target {W}x{H}, base {W0}x{H0}, zoom {zoom}")


def zoom_big(big, W0, H0, W, H, z):
    """The upscaled base shrunk as zoom_screen shrinks the 1x one: the same source point for every 4x pixel centre
    (destination 1x coordinates -> source 1x -> source 4x), cubic, a little blur first against aliasing."""
    v4, u4 = np.mgrid[0:H * S, 0:W * S].astype(np.float64)
    v, u = (v4 + 0.5) / S - 0.5, (u4 + 0.5) / S - 0.5
    sv = (v + 0.5 - H / 2) / z + H0 / 2 - 0.5
    su = (u + 0.5 - W / 2) / z + W0 / 2 - 0.5
    at = [(sv + 0.5) * S - 0.5, (su + 0.5) * S - 0.5]
    sig = 0.5 * np.sqrt(max(1 / z ** 2 - 1, 0))
    out = np.stack([ndi.map_coordinates(ndi.gaussian_filter(big[..., c], sig), at, order=3, mode="mirror")
                    for c in range(3)], -1)
    known = (sv >= -0.5) & (sv <= H0 - 0.5) & (su >= -0.5) & (su <= W0 - 0.5)
    return out, known


def compose(work, extract, out, looks):
    out.mkdir(parents=True, exist_ok=True)
    def upscaled(name):   # the model's picture with the source's fine texture put back, as the main pack's tiles
        src = Image.open(work / "src" / name).convert("RGB")      # (hd_upscale grain 0.7 / restore 1.5): the model
        big = Image.open(work / "x4" / name).convert("RGB")       # smooths the grass's grain away tile by tile
        return np.asarray(U.grain(src, big, 0.7, 1.5), np.float64)

    base_big = upscaled("base.png")
    for n in looks:
        d = np.load(work / f"look{n}.npz")
        W, H, W0, H0 = (int(d[k]) for k in ("W", "H", "W0", "H0"))
        z = float(d["z"])
        A = upscaled(f"look{n}.png")
        B, known = zoom_big(base_big, W0, H0, W, H, z)
        # where the picture is the base's: the look's colour (A, blurred) plus the base's fine detail (B's high
        # frequencies); the stage's new surfaces and the outpainted padding: A as it is; soft seams
        changed = np.asarray(Image.fromarray(d["changed"]).resize((W * S, H * S), Image.BILINEAR), np.float64)
        m = known.astype(np.float64) * np.clip(1 - changed / 0.05, 0, 1)
        m = ndi.gaussian_filter(ndi.minimum_filter(m, 2 * S + 1), S)
        if "marks" in d.files:   # the cracks: A inside a crisp outline (a quarter of the 1x mark, a 1-texel seam)
            marks = np.asarray(Image.fromarray(d["marks"]).resize((W * S, H * S), Image.BILINEAR), np.float64)
            m = np.minimum(m, 1 - ndi.gaussian_filter((marks > 0.25).astype(np.float64), 0.7))
        lo = lambda x: np.stack([ndi.gaussian_filter(x[..., c], DETAIL_SIGMA) for c in range(3)], -1)  # noqa: E731
        pic = A + m[..., None] * (lo(A) + (B - lo(B)) - A)
        # the game's 1x colours (palette 0 of the fitted look) as the local colour
        src = Image.open(extract / f"{NAMES[n]}.png").convert("RGB")
        img = Image.fromarray(np.clip(pic + 0.5, 0, 255).astype(np.uint8))
        pic = pic + U.low_difference(src, img, 1.5)
        Image.fromarray(np.clip(pic + 0.5, 0, 255).astype(np.uint8)).save(out / f"{NAMES[n]}.png")
        print(f"look {n}: {out / NAMES[n]}.png ({W * S}x{H * S}), base detail on {m.mean() * 100:.0f} %")


def main():
    a = sys.argv[1:]
    if not a or a[0] not in ("prep", "compose"):
        sys.exit("usage: hd_looks.py prep <work dir> [looks] | compose <work dir> <extract dir> <out dir> [looks]")
    if a[0] == "prep":
        prep(Path(a[1]), [x if x.endswith("L") else int(x) for x in a[2:]] or [0, 1, 2, 3, 4])
    else:
        compose(Path(a[1]), Path(a[2]), Path(a[3]), [x if x.endswith("L") else int(x) for x in a[4:]] or [0, 1, 2, 3, 4])


if __name__ == "__main__":
    main()
