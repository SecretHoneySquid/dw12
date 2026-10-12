# Render each effect part of a DW2 skill on its own (original texture, palettes and texture animation; DW1 ticks) as rows of side + front views, to decide where a converted part should play.
#   python dw2_fx_preview.py <dw2 extracted dir> <dw2_skills.json> <skill id> <out.png> [every=2]
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw2_fx_efe as F  # noqa: E402
import efe_sim as S  # noqa: E402
import tim as T  # noqa: E402

TILE, ZOOM = 150, 0.08


def palette(model, clut):
    words = F.palette_words(model, clut)
    return [(*F.rgb(c), 1 if c else 0) for c in words]


def draw_part(acc, part, t, front):
    m = part.model
    idx, sw = m.tim.indices(), m.tim.width_px
    for tr in part.tracks:
        i = t - tr["start"]
        if not 0 <= i < len(tr["rows"]) or tr["rows"][i][6] == 0:
            continue
        r = tr["rows"][i]
        R = S.mul(S.mul(S.rot_y(r[4]), S.rot_x(r[3])), S.rot_z(r[5]))
        state = part.state_at(tr["start"] + i)
        bone = m.bones[tr["bone"]]
        pts = []
        for v in bone["verts"]:
            w = S.app(R, [v[k] / F.SCALE * r[6 + k] / 4096 for k in range(3)])
            w = [w[k] + r[k] for k in range(3)]
            pts.append((TILE / 2 + (w[0] if front else w[2]) * ZOOM, TILE * 0.75 + w[1] * ZOOM))
        for p in bone["quads"] + bone["tris"]:
            clut, uv = part.poly_source(p, state)
            pal = palette(m, clut)
            for tri in ([(0, 1, 2), (1, 3, 2)] if len(p["v"]) == 4 else [(0, 1, 2)]):
                S.raster_src(acc, [pts[p["v"][j]] for j in tri], [uv[j] for j in tri], idx, sw, pal, p["semi"])


def main():
    xdir, skills_json, sid, out = sys.argv[1:5]
    every = int(sys.argv[5]) if len(sys.argv) > 5 else 2
    skill = {s["id"]: s for s in json.loads(Path(skills_json).read_text())}[int(sid, 0)]
    parts = []
    for key, k in F.FX_KEYS.items():
        if skill["fx"][k]:
            p = F.Part(xdir, skill["fx"][k], skill["fx"][k + 3], {"fx": key})
            p.name = f"{key} model {skill['fx'][k]}"
            parts.append(p)
    ticks = list(range(0, max(p.delay + p.ticks for p in parts), every))
    rows = []
    for p in parts:
        for front in (False, True):
            row = []
            for t in ticks:
                acc = [[[0, 0, 0] for _ in range(TILE)] for _ in range(TILE)]
                for x in range(TILE):
                    acc[int(TILE * 0.75)][x] = [35, 35, 35]
                if t >= p.delay:
                    draw_part(acc, p, t - p.delay, front)
                row.append(acc)
            rows.append(row)
        print(f"row {len(rows) - 1}-{len(rows)}: {p.name} (side, front), visible from tick {p.delay}, "
              f"{len(p.tracks)} bones, texture animation entries {len(p.texanim)}")
    img = [[(0, 0, 0)] * (TILE * len(ticks)) for _ in range(TILE * len(rows))]
    for ri, row in enumerate(rows):
        for ci, acc in enumerate(row):
            for y in range(TILE):
                for x in range(TILE):
                    img[ri * TILE + y][ci * TILE + x] = tuple(min(255, c) for c in acc[y][x])
            for x in range(TILE):                     # tile separators
                img[ri * TILE][ci * TILE + x] = (60, 60, 90)
    T.write_png(out, TILE * len(ticks), TILE * len(rows), img)
    print(f"wrote {out}: {skill['name']}, ticks {ticks[0]}..{ticks[-1]} every {every}")


if __name__ == "__main__":
    main()
