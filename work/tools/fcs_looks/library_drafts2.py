# Preview drafts, round 2: the user's pick C (the 3D stone manor) bigger, with a proper arched double door and a portico, in two sizes (C+ and C++), finished (look 1, look 4, night) and under construction (look 0), with scale figures and the cells -> work/out/library_20261112/drafts2 (pictures only).
#   python -P -E work/tools/fcs_looks/library_drafts2.py [C+ C++]      (numpy, scipy, PIL; reads work/out/fcs_looks)
# Reuses library_drafts.py (round 1: materials from screen 35, the meadow's camera and sun, cells, panels) without
# changing it. The building is rendered once per stage; its colour, coverage, glow and the shadow it casts are then
# laid over each look's picture (day of looks 0 / 1 / 4, night of look 1), so the four views agree.
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
import common as C  # noqa: E402
import crater as K  # noqa: E402
import library_drafts as LD  # noqa: E402
import tower_drafts as TD  # noqa: E402

D, CAM, W, H = LD.D, LD.CAM, LD.W, LD.H
OUT = C.ROOT / "work/out/library_20261112/drafts2"
YAW = math.radians(25)             # as round 1: the front looks down-right at the meadow
# Sizes in world units (DW1 heights: the Tamer 300, Champions 400-430 (Greymon 400, Kabuterimon 430), Ultimates up
# to 480, WarGreymon 622; the Battle Tower's door: 300 wide, 330 tall on a 90 plinth; round 1's C: 1500 x 900, eaves
# 780, a 220 x 330 door)
SIZES = {
    "C+": {"w": 2100.0, "d": 1150.0, "storeys": 2, "storey": 560.0, "door_w": 460.0, "door_h": 600.0,
           "bays": 6, "portico_h": 900.0, "portico_w": 1100.0, "front": (-1850.0, 2620.0), "slide": -150.0},
    "C++": {"w": 2700.0, "d": 1350.0, "storeys": 3, "storey": 520.0, "door_w": 520.0, "door_h": 680.0,
            "bays": 8, "portico_h": 1080.0, "portico_w": 1260.0, "front": (-1850.0, 2640.0), "slide": -380.0},
}
BASE = 90.0                         # the plinth's height (the floor inside)


def frame():
    e = np.array([math.cos(YAW), math.sin(YAW)])
    n = np.array([-e[1], e[0]])
    if n @ (-CAM.forward[[0, 2]]) < 0:
        n = -n
    return e, n


def geometry(s):
    """(centre, e, n): the facade's middle at s["front"] (the wall line), moved along e by s["slide"] (the extra
    width grows mostly to the left, into the trees, keeping the right end clear of the path in)."""
    e, n = frame()
    front = np.array(s["front"]) + e * s["slide"]
    return front - n * s["d"] / 2, e, n


def arch(m, p, t, r, h, mat, seg=10, depth=0.0, n=None):
    """A half disc in the facade plane (centre p (x, z) at height h, radius r, along t): the door's fanlight."""
    a = np.linspace(0, np.pi, seg + 1)
    off = (n * depth) if n is not None else np.zeros(2)
    verts = [[p[0] + off[0], -h, p[1] + off[1]]]
    for x in a:
        q = p + t * (-math.cos(x) * r) + off
        verts.append([q[0], -(h + math.sin(x) * r), q[1]])
    m.add(np.array(verts), [[0, i, i + 1] for i in range(1, seg + 1)], mat)


def voussoirs(m, c, e, n, a0, b, r, h, mat, seg=9, w=70.0):
    """Stones around an arch: small boxes along a half circle (centre a0 across, b out, height h)."""
    for k in range(seg):
        x = math.pi * (k + 0.5) / seg
        a = a0 - math.cos(x) * (r + w / 2)
        hh = h + math.sin(x) * (r + w / 2)
        LD.bx(m, c, e, n, a, b, w * 0.9, 30, hh - w / 2, hh + w / 2, mat)


def entrance(m, c, e, n, s, finished):
    """The arched double door (two leaves, a mullion, a lit fanlight, stone jambs and voussoirs), the portico (four
    columns, an entablature, a pediment) and wide steps up to the plinth."""
    fr, dw, dh = s["d"] / 2, s["door_w"], s["door_h"]
    pw, ph, pdep = s["portico_w"], s["portico_h"], 420.0
    for j in range(5):                                                     # steps: the widest at the bottom
        LD.bx(m, c, e, n, 0, fr + pdep + 70 + 55 * j, pw + 180 - 30 * j, 60, 0, BASE - 18 * j, "stone_dark")
    LD.bx(m, c, e, n, 0, fr + pdep / 2 + 20, pw + 60, pdep + 40, 0, BASE, "stone_dark")    # the portico's floor
    k = iter(range(1000))
    if finished:
        for sa in (-1, 1):                                                 # leaves, jambs
            LD.quad(m, c + e * sa * dw / 4 + n * (fr + 3), e, dw / 2 - 12, BASE, BASE + dh, f"decal:door:{next(k)}")
            LD.bx(m, c, e, n, sa * (dw / 2 + 35), fr + 12, 70, 30, BASE, BASE + dh, "stone_light")
        LD.bx(m, c, e, n, 0, fr + 8, 22, 18, BASE, BASE + dh, "stone_dark")                 # the mullion
        arch(m, c + n * (fr + 3), e, dw / 2, BASE + dh, f"decal:window:{next(k)}")          # the fanlight
        voussoirs(m, c, e, n, 0, fr + 14, dw / 2, BASE + dh, "stone_light")
        LD.bx(m, c, e, n, 0, fr + 14, dw + 140, 30, BASE + dh - 26, BASE + dh, "stone_light")  # the impost
    else:                                                                   # the opening, a timber arch frame
        for sa in (-1, 1):
            p = c + e * sa * (dw / 2) + n * (fr + 20)
            TD.beam(m, (p[0], BASE, p[1]), (p[0], BASE + dh, p[1]), 40, "timber_new")
        p0, p1 = c - e * dw / 2 + n * (fr + 20), c + e * dw / 2 + n * (fr + 20)
        TD.beam(m, (p0[0], BASE + dh, p0[1]), (p1[0], BASE + dh, p1[1]), 40, "timber_new")
        return
    for sa in (-1, 1):                                                     # the portico's columns and lanterns
        for a in (pw / 2 - 70, dw / 2 + 90):           # the inner pair clear of the door
            q = c + e * sa * a + n * (fr + pdep - 40)
            TD.cyl(m, q, 48, 40, BASE, ph, 12, "stone_light")
            TD.box(m, q, 120, 120, BASE, BASE + 40, "stone_dark", yaw=YAW)
            TD.box(m, q, 120, 120, ph - 40, ph, "stone_dark", yaw=YAW)
        LD.bx(m, c, e, n, sa * (dw / 2 + 110), fr + 20, 40, 40, BASE + dh * 0.62, BASE + dh * 0.62 + 50, "lamp")
    LD.bx(m, c, e, n, 0, fr + pdep / 2, pw + 40, pdep + 30, ph, ph + 70, "stone_dark")      # the entablature
    pc = c + n * (fr + pdep / 2)
    LD.roof(m, pc, n, e, pdep + 60, pw + 80, ph + 70, ph + 70 + pw * 0.28, "slate", gable_mat="stone_light")


def manor(s, stage):
    """C bigger: s["storeys"] storeys of s["storey"], s["bays"] window bays a storey across the front (the door's bay
    left open on the ground floor), string courses, a slate roof with two chimneys; construction: walls a third up,
    a timber frame, rafters, chimney stubs, the door's timber arch, a scaffold over the whole front, site props."""
    c, e, n = geometry(s)
    w, d, sh, ns = s["w"], s["d"], s["storey"], s["storeys"]
    eav = BASE + ns * sh
    rid = eav + d * 0.62
    m, front = TD.Mesh(), TD.Mesh()
    LD.bx(m, c, e, n, 0, 0, w + 60, d + 60, 0, BASE, "stone_dark")               # the plinth
    fr = d / 2
    if stage == "finished":
        LD.bx(m, c, e, n, 0, 0, w, d, BASE, eav, "stone_sw")
        LD.roof(m, c, e, n, w + 100, d + 140, eav, rid, "slate")
        for a in (-0.3, 0.32):                                                    # chimneys
            LD.bx(m, c, e, n, w * a, -d * 0.12, 170, 170, eav, rid + 260, "stone_sw")
            LD.bx(m, c, e, n, w * a, -d * 0.12, 200, 200, rid + 260, rid + 300, "stone_dark")
        for f in range(1, ns):                                                    # string courses
            LD.bx(m, c, e, n, 0, fr + 6, w + 10, 20, BASE + f * sh - 14, BASE + f * sh + 14, "stone_dark")
        LD.bx(m, c, e, n, 0, fr + 8, w + 30, 24, eav - 30, eav, "stone_dark")    # the cornice
        k = iter(range(1000))
        bays = np.linspace(-w / 2 + w / (2 * s["bays"] + 2) * 1.6, w / 2 - w / (2 * s["bays"] + 2) * 1.6, s["bays"])
        ww, wh = min(190.0, w / (s["bays"] * 2.3)), sh * 0.55
        for f in range(ns):
            h0 = BASE + f * sh + sh * 0.22
            for a in bays:
                if f == 0 and abs(a) < s["portico_w"] / 2 + ww * 0.4:
                    continue                                                       # the portico's bay
                LD.bx(m, c, e, n, a, fr + 5, ww + 30, 16, h0 - 26, h0 - 6, "stone_dark")      # sill
                LD.bx(m, c, e, n, a, fr + 5, ww + 30, 16, h0 + wh + 6, h0 + wh + 30, "stone_light")  # lintel
                LD.quad(m, c + e * a + n * (fr + 2), e, ww, h0, h0 + wh, f"decal:window:{next(k)}")
            for b in np.linspace(-d / 2 + 260, d / 2 - 260, 2 if d < 1300 else 3):   # the left side shows
                LD.quad(m, c - e * (w / 2 + 2) + n * b, n, ww, h0, h0 + wh, f"decal:window:{next(k)}")
        entrance(m, c, e, n, s, True)
    else:
        LD.walls(m, c, e, n, w, d, BASE, BASE + sh * 0.7)
        LD.posts(m, c, e, n, w, d, BASE + sh * 0.7, eav)
        LD.rafters(m, c, e, n, w + 100, d + 140, eav, rid)
        for a in (-0.3, 0.32):
            LD.bx(m, c, e, n, w * a, -d * 0.12, 170, 170, BASE, BASE + sh * 1.1, "stone_sw")
        entrance(m, c, e, n, s, False)
        decks = tuple(BASE + sh * (f + 0.7) for f in range(ns))
        LD.scaffold(front, c, e, n, -w / 2 - 60, w / 2 + 60, fr + 560, eav + 120, step=450, decks=decks)
        LD.site_props(front, c, e, n, w / 2 - 520, fr + 780, heap=(380, -120), lamp=(-w + 700, -160))
    fp = [c + e * sa * (w / 2 + 60) + n * sb * (d / 2 + 60) for sa, sb in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    fp_front = [c + e * sa * (s["portico_w"] / 2 + 150) + n * (d / 2 + 420 + 70 + 55 * 4 + 40) for sa in (1, -1)]
    fp = [fp[0], fp[1], c + e * (w / 2 + 60) + n * (d / 2 + 60), fp_front[0], fp_front[1],
          c - e * (w / 2 + 60) + n * (d / 2 + 60)]
    door_pt = c + n * (d / 2 + 420 + 70 + 55 * 4 + 40)
    return [m, front], c, e, n, fp, door_pt, n


def render_layers(meshes, sw):
    """The meshes through the meadow's camera: (colour, coverage, glow, ground light factor), to lay over any
    look's picture (LD.render's steps, split so one render serves every view)."""
    Pw, tris, mats = LD.merge([mm for mm in meshes if mm.P])
    px, py, _ = CAM.project(Pw)
    box = (max(0, int(px.min()) - 2), max(0, int(py.min()) - 2), min(W, int(px.max()) + 3), min(H, int(py.max()) + 3))
    F = C.Frag(CAM, Pw, tris, box, 3)
    L = C.sun_dir(CAM)
    lit, _, _ = K.light(F.P, F.N, Pw, tris, CAM, L, nsky=16)
    rock = K.rock_texture()
    alb, em = np.zeros((len(F.P), 3)), np.zeros((len(F.P), 3))
    fm = mats[F.t]
    for mat in set(fm):
        sel = fm == mat
        alb[sel], em[sel] = LD.shade(mat, F.P[sel], F.N[sel], sw, rock)
    col = alb * lit[:, None] + em
    reg, _ = F.resolve(np.concatenate([col, np.ones((len(col), 1)), em], 1))
    gy, gx = np.mgrid[0:H, 0:W]
    g, ok = CAM.ground(gx.ravel() + 0.5, gy.ravel() + 0.5)
    cc = Pw.mean(0)
    near = ok & (np.hypot(g[:, 0] - cc[0], g[:, 2] - cc[2]) < 3200)
    gl = np.ones(H * W)
    gl[near] = np.minimum(K.light(g[near], np.tile([0.0, -1.0, 0.0], (int(near.sum()), 1)), Pw, tris, CAM, L,
                                  nsky=16)[0], 1.0)
    x0, y0, x1, y1 = box
    rgb, cover, glow = np.zeros((H, W, 3)), np.zeros((H, W)), np.zeros((H, W, 3))
    rgb[y0:y1, x0:x1] = reg[..., :3]
    cover[y0:y1, x0:x1] = reg[..., 3]
    glow[y0:y1, x0:x1] = reg[..., 4:7]
    return rgb, cover, glow, (0.4 + 0.6 * gl.reshape(H, W))


def lay(base, lay_, n, night=False, finished=True):
    """The rendered building over a look's picture: its shadow on the ground, its colour where it covers, the glow of
    its lamps; graded with the look (LD.look_grade); at night (base = the look's night picture) the day composite is
    turned to night the way round 1 did (LD.night_of), lamps kept."""
    rgb, cover, glow, shadow = lay_
    keep = np.clip(glow.max(-1) / 120, 0, 1) if finished else np.zeros((H, W))
    day = LD.look(n) if night else base
    out = rgb + day * shadow[..., None] * (1 - cover[..., None])     # rgb is premultiplied by coverage (F.resolve)
    out = np.clip(out + 0.3 * C.blur(glow, 2.0) + 0.15 * C.blur(glow, 6.0), 0, 255)
    out = out * (1 - cover[..., None]) + LD.look_grade(out, keep, n) * cover[..., None]
    if night:
        out = base * (1 - cover[..., None]) + LD.night_of(out, keep, n) * cover[..., None]
    return out


def figures(img, door_pt, n):
    """Scale figures in front of the door (close-ups only): the Tamer 300, a Champion 430 (Kabuterimon), WarGreymon
    622 as outlined boxes standing 250 out from the door's foot, and the Battle Tower door's 330 as a dashed bar."""
    im = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))
    d = ImageDraw.Draw(im)
    e = np.array([n[1], -n[0]])
    for k, (h, r, col, lab) in enumerate(((300, 60, (255, 255, 255), "Tamer 300"), (430, 110, (255, 220, 0),
                                                                                       "Champion 430"),
                                          (622, 120, (255, 90, 90), "WarGreymon 622"))):
        p = door_pt + n * 330 + e * (-300 + 300 * k)
        lo = CAM.project(np.array([[p[0] - e[0] * r, 0.0, p[1] - e[1] * r], [p[0] + e[0] * r, 0.0, p[1] + e[1] * r],
                                   [p[0] - e[0] * r, -h, p[1] - e[1] * r], [p[0] + e[0] * r, -h, p[1] + e[1] * r]]))
        xs, ys = lo[0], lo[1]
        d.polygon([(xs[0], ys[0]), (xs[1], ys[1]), (xs[3], ys[3]), (xs[2], ys[2])], outline=col)
        d.text((xs[2] - 2, ys[2] - 11), lab, fill=col)
    return np.asarray(im, np.float64)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    opts = sys.argv[1:] or list(SIZES)
    sw = LD.swatches()
    l1, l4c = D.read_dir(C.OUT / "look1")[3], D.read_dir(C.OUT / "look4")[3]
    l4 = json.loads((C.OUT / "look4" / "look.json").read_text(encoding="utf-8"))
    crater4 = set(l4["blocked"]) | set(l4["rim"]) | set(l4["ring"])
    tower = set(json.loads((C.OUT / "look1" / "look.json").read_text(encoding="utf-8"))["blocked"])
    scr = LD.SCR
    marks = {f"arrival {k}": D.cell_at(ex["spawn_x"], ex["spawn_z"]) for k, ex in enumerate(scr["entities"]["exits"][:4])}
    marks["NPC 0 (Jijimon)"] = D.cell_at(scr["entities"]["npcs"][0]["x"], scr["entities"]["npcs"][0]["z"])
    manhole = D.cell_at(*LD.ground(80.0, 155.0))                  # the red disc at the left edge (picture 80, 155)
    marks["the red disc (manhole)"] = manhole
    report, tiles, panels = {}, [], []
    for o in opts:
        s = SIZES[o]
        mf, c, e, n, fp, door_pt, door_n = manor(s, "finished")
        mc, *_ = manor(s, "construction")
        fin_l = render_layers(mf, sw)
        con_l = render_layers(mc, sw)
        fin = lay(LD.look(1), fin_l, 1)
        con = lay(LD.look(0), con_l, 0, finished=False)
        nig = lay(LD.look(1, "night"), fin_l, 1, night=True)
        l4img = lay(LD.look(4), fin_l, 4)
        tag = o.replace("+", "p")
        for a, name in ((fin, "finished_look1_day"), (con, "construction_look0_day"), (nig, "finished_look1_night"),
                        (l4img, "finished_look4_day")):
            LD.save(a, OUT / f"{tag}_{name}.png")
        box = (0, 0, 330, 220)
        crop = [Image.fromarray(np.clip(figures(a, door_pt, door_n), 0, 255).astype(np.uint8)).crop(box)
                for a in (fin, con)]
        cl = Image.new("RGB", (2 * 2 * box[2] + 8, 2 * box[3]), (20, 20, 20))
        for k, c_ in enumerate(crop):
            cl.paste(c_.resize((2 * box[2], 2 * box[3]), Image.LANCZOS), (k * (2 * box[2] + 8), 0))
        cl.save(OUT / f"{tag}_closeup_2x.png")
        solid = np.maximum(fin_l[1], con_l[1])
        blocked, door, appr = LD.cells(solid, fp, door_pt, door_n, door_w=s["door_w"] / 2 + 60)
        everything = set(blocked + door + appr)
        hits = {"crater_look4": sorted(crater4 & everything), "tower": sorted(tower & everything),
                "triggers_look1": sorted(i for i in everything if l1[i] not in (0, 0x80)),
                "arrivals_or_marks": sorted(k for k, cell in marks.items()
                                            if cell in everything)}
        mine = np.array([(i % D.GRID, i // D.GRID) for i in blocked + door])
        near = {k: round(float(np.min(np.hypot(mine[:, 0] - cc[0], mine[:, 1] - cc[1]))), 1) for k, cc in marks.items()}
        dpic = CAM.project(np.array([[door_pt[0], 0.0, door_pt[1]]]))
        report[o] = {"size": {k: v for k, v in s.items() if k not in ("front",)},
                     "door_world": [round(float(v)) for v in door_pt],
                     "door_picture": [round(float(dpic[0][0]), 1), round(float(dpic[1][0]), 1)],
                     "door_cells": door, "approach_cells": appr, "blocked_cells": blocked,
                     "walkable_cells_lost": len([i for i in blocked if l1[i] == 0]), "conflicts": hits,
                     "cells_to_nearest": near}
        print(o, "door", report[o]["door_world"], report[o]["door_picture"], len(door), "door cells,", len(blocked),
              "blocked; conflicts", {k: len(v) for k, v in hits.items()}, near, flush=True)
        panels.append(LD.spot_panel(fin, l1, [(blocked, (255, 40, 40, 110)), (appr, (60, 220, 90, 130)),
                                              (door, (255, 220, 0, 190))],
                                    f"{o}: {s['w']:.0f} x {s['d']:.0f}, {s['storeys']} storeys, door "
                                    f"{s['door_w']:.0f} x {s['door_h']:.0f} (look 1)\nnew: blocked red, door step-on "
                                    "yellow, approach green\nfaint: the look's own collision; cyan arrivals, magenta "
                                    "Jijimon", solid))
        tiles.append([Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).crop((0, 0, 400, 250))
                      for a in (fin, con, nig, l4img)])
    (OUT / "cells.json").write_text(json.dumps(report) + "\n", encoding="utf-8")
    cols = ((255, 60, 60, 90), (60, 160, 255, 90))
    allc = [(report[o]["blocked_cells"] + report[o]["door_cells"], col) for o, col in zip(opts, cols)]
    panels.append(LD.spot_panel(LD.look(4), l4c, allc, "look 4 (biggest crater; its rim / touch cells faint yellow):\n"
                                + ", ".join(f"{o} {c}" for o, c in zip(opts, ("red", "blue")))
                                + " = blocked + door cells"))
    while len(panels) % 2:
        panels.append(Image.new("RGB", (W, H)))
    sp = Image.new("RGB", (2 * W + 6, (len(panels) // 2) * (H + 6)), (0, 0, 0))
    for k, pnl in enumerate(panels):
        sp.paste(pnl, ((k % 2) * (W + 6), (k // 2) * (H + 6)))
    sp.save(OUT / "spots.png")
    heads = ["finished (look 1, day)", "under construction (look 0, day)", "finished (look 1, night)",
             "finished in look 4 (day)"]
    tw, th, hh = 400, 250, 22
    sheet = Image.new("RGB", (4 * (tw + 6), hh + len(tiles) * (th + hh + 6)), (24, 24, 24))
    d = ImageDraw.Draw(sheet)
    for j, h_ in enumerate(heads):
        d.text((j * (tw + 6) + 6, 5), h_, fill=(255, 255, 255))
    for i, (o, row) in enumerate(zip(opts, tiles)):
        y = hh + i * (th + hh + 6)
        s = SIZES[o]
        d.text((6, y + 4), f"{o}: {s['w']:.0f} x {s['d']:.0f}, {s['storeys']} storeys, arched double door "
                           f"{s['door_w']:.0f} x {s['door_h']:.0f} + fanlight, portico", fill=(255, 230, 0))
        for j, t_ in enumerate(row):
            sheet.paste(t_, (j * (tw + 6), y + hh))
    sheet.save(OUT / "00_sheet.png")


if __name__ == "__main__":
    main()
