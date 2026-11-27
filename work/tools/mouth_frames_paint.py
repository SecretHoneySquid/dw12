# Painted mouth frames for the added species whose mouth is painted on the face (no jaw part): pixel art in the
# palette row the face's primitives sample there, for species_mouth_frames.py (2026-11-19, agent N; the user: "gomamon
# doesnt have a mouth. its just closed all the time. looks a bit uncanny"; on the frames: "looks good", on the
# Gomamon and Mushroomon GIFs: "looks good on both!"). Prototypes and renders: work/out/mouth_jawless_20261119.
# A painter takes the face rect's texels as the build made them (rows of palette indices) and returns
#   {"dst": (x, y, w, h), "row": palette row, "palette": {index: (r, g, b)}, "frames": {name: rows}}
# with "closed" among the frames (the face as it was, or redrawn); "palette" lists entries the frames give a mouth
# colour (species_mouth_frames.py refuses one that a texel outside the face rect uses). x and w are multiples of 4
# (the game copies 16-bit units).
import math

# ---------------------------------------------------------------- Gomamon (GOMA)
# One half of his mouth (the face's texture is mirrored about u = 0, his nose line), face rect (0, 0) 20 x 26, row 4.
#   open:   a wide open happy grin like his official art: black lip line, a dark red mouth, the throat darker under
#           the upper lip, a pink tongue at the bottom, his two little fangs hanging from the top near the corners;
#   half:   the same grin less open (talking, between chomps);
#   closed: his old closed smile with the fangs, its dark olive / dark grey redrawn with the row's black and grey (so
#           those two entries are free for the mouth colours);
#   sad:    a small closed frown.
# Row 4 entries 0 (unused), d, f (unused), c become the mouth's dark red, darkest red, pink and dark pink.
G_DST = (0, 0, 20, 26)
G_SKIN, G_SKIN_HI, G_SKIN_LO = 0x3, 0x2, 0x5     # e6e6e6, f6f6f6, cdd5d5
G_GREY, G_BLACK = 0x8, 0xE                       # a4a4a4, 080808
G_FANG, G_FANG_HI, G_FANG_LO = 0x6, 0x1, 0x9     # cdbd8b, fff6bd, 94835a
G_RED, G_THROAT, G_PINK, G_PINK_LO = 0x0, 0xD, 0xF, 0xC


def _g_lip_top(u):
    """The upper lip line's v at u (0 = the nose line): a gentle smile up to the corner (u 17.5, v 5)."""
    u = abs(u)
    return 8.6 + 1.2 * math.sin(min(u, 11.0) / 11.0 * math.pi / 2) - max(0.0, u - 11.0) ** 1.6 * 0.42


def _g_base(original, puffs=True):
    """The face rect with the old mouth painted out: the skin as it is around it (rows 0-1 and 23+), and the
    muzzle's puffs above the lip as they were."""
    w, h = G_DST[2], G_DST[3]
    b = [[G_SKIN] * w for _ in range(h)]
    for j in range(h):
        for i in range(w):
            if j <= 1 or j >= 23:
                b[j][i] = original[j][i]
            elif puffs and j + 0.5 < _g_lip_top(i + 0.5) - 1.0 and original[j][i] in (G_SKIN, G_SKIN_HI, G_SKIN_LO):
                b[j][i] = original[j][i]
    return b


def _g_grin(original, depth, tongue=True):
    """An open grin `depth` texels deep at the nose line (the bottom curve rises to the corners)."""
    b = _g_base(original)
    w, h = G_DST[2], G_DST[3]
    corner = 17.4
    bot = lambda u: _g_lip_top(u) + depth * math.sqrt(max(0.0, 1 - (abs(u) / corner) ** 2.2))  # noqa: E731
    inside = lambda u, v: abs(u) < corner and _g_lip_top(u) + 0.5 < v < bot(u)  # noqa: E731
    for j in range(h):
        for i in range(w):
            u, v = i + 0.5, j + 0.5
            if inside(u, v):
                b[j][i] = G_THROAT if v < _g_lip_top(u) + 1.9 + depth * 0.12 else G_RED
                if tongue and depth > 5:
                    t_top = bot(0) - depth * 0.42 + (u / 10.5) ** 2 * depth * 0.42
                    if u < 10.5 and v > t_top:
                        b[j][i] = G_PINK_LO if (v < t_top + 1.0 or u < 0.9) else G_PINK
    for j in range(h):   # outline: black round the mouth, a soft grey just above the upper lip
        for i in range(w):
            u, v = i + 0.5, j + 0.5
            if inside(u, v):
                continue
            if any(inside(u + du, v + dv) for du in (-1, 0, 1) for dv in (-1, 0, 1)):
                b[j][i] = G_BLACK
            elif u < corner + 1 and _g_lip_top(u) - 1.2 < v <= _g_lip_top(u) - 0.5:
                b[j][i] = G_SKIN_LO if b[j][i] == G_SKIN else b[j][i]
    for (i, j, c) in ((17, 4, G_BLACK), (18, 4, G_GREY), (18, 3, G_GREY)):   # the corner's tick up the cheek
        b[j][i] = c
    for i, ln in ((11, 2), (12, 3), (13, 3), (14, 2)):   # the fangs, from the upper lip near the corners
        top = int(_g_lip_top(i + 0.5) + 0.5) + 1
        for k in range(ln):
            if inside(i + 0.5, top + k + 0.5):
                b[top + k][i] = (G_FANG_HI if (k == 0 and i in (12, 13)) else
                                 G_FANG if k < ln - 1 or i in (12, 13) else G_FANG_LO)
    return b


def _g_closed(original):
    swap = {0xC: G_BLACK, 0xD: G_GREY}
    return [[swap.get(v, v) for v in line] for line in original]


def _g_sad(original):
    b = _g_base(original, puffs=False)
    for i in range(0, 12):
        v = 12.2 + (i / 11.5) ** 2 * 3.2
        j = int(v)
        b[j][i] = G_BLACK
        if v - j > 0.55 and j + 1 < len(b):
            b[j + 1][i] = G_GREY
        elif v - j < 0.3:
            b[j - 1][i] = G_SKIN_LO
    b[11][0] = G_SKIN_LO
    return b


def paint_goma(original):
    return {"dst": G_DST, "row": 4,
            "palette": {G_RED: (0x8a, 0x18, 0x28), G_THROAT: (0x4a, 0x08, 0x12), G_PINK: (0xf0, 0x80, 0x90),
                        G_PINK_LO: (0xc0, 0x48, 0x5c)},
            "frames": {"open": _g_grin(original, 13.5), "half": _g_grin(original, 7.0), "closed": _g_closed(original),
                       "sad": _g_sad(original)}}


# ---------------------------------------------------------------- Mushroomon (MUSH)
# His toothy grin, face rect (4, 44) 24 x 18, row 5. closed: the grin as it is; half / open: the upper lip curve and
# the top three rows of teeth kept, the lower teeth giving way to a dark mouth (a half ellipse under the teeth,
# outlined in the row's dark brown), deeper for open; the chin crease under the grin filled with the skin around it.
# Row 5 entry d (unused) becomes the mouth's dark red.
M_DST = (4, 44, 24, 18)


def _skin_of_row(blk, j, cols, dark):
    vals = [blk[j][i] for i in cols if blk[j][i] not in dark]
    return max(set(vals), key=vals.count) if vals else blk[j][cols[0]]


def paint_mush(original):
    X0, Y0, W, H = M_DST
    DARK, LINE, INNER = 0xD, 0x2, 0x0
    out = {"closed": [list(r) for r in original]}
    for name, ry in (("half", 3.6), ("open", 6.6)):
        b = [list(r) for r in original]
        for y in range(56, 62):
            for x in range(9, 21):
                b[y - Y0][x - X0] = _skin_of_row(original, y - Y0, [c - X0 for c in (5, 6, 7, 8, 21, 22, 23, 24)],
                                                 {2, 3, 4, 5, 0xA, 0xB, 0xC})
        cx, cy, rx = 14.5, 51.6, 7.6
        inside = lambda x, y: y >= cy and ((x + 0.5 - cx) / rx) ** 2 + ((y + 0.5 - cy) / ry) ** 2 <= 1.0  # noqa
        for y in range(Y0, Y0 + H):
            for x in range(X0, X0 + W):
                if inside(x, y):
                    b[y - Y0][x - X0] = DARK
        for y in range(Y0 + 7, Y0 + H):
            for x in range(X0, X0 + W):
                if not inside(x, y) and any(inside(x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)):
                    b[y - Y0][x - X0] = LINE
        for x in range(10, 20):
            if inside(x, 52):
                b[52 - Y0][x - X0] = INNER if name == "open" else LINE
        out[name] = b
    return {"dst": M_DST, "row": 5, "palette": {DARK: (0x52, 0x18, 0x18)}, "frames": out}




# ---------------------------------------------------------------- helpers for the painters below


def _copy(b):
    return [list(r) for r in b]


def _outline(b, inside, colour, x0, y0, rows=None):
    """Texels next to (8-neighbour) a shape's inside, outside it, get `colour`."""
    h, w = len(b), len(b[0])
    for j in range(h):
        for i in range(w):
            u, v = x0 + i + 0.5, y0 + j + 0.5
            if inside(u, v) or (rows and j not in rows):
                continue
            if any(inside(u + du, v + dv) for du in (-1, 0, 1) for dv in (-1, 0, 1)):
                b[j][i] = colour


# (2026-11-19, the user on the stills: "rest is good": Candlemon, Apemon and Floramon as drawn here)
# ---------------------------------------------------------------- Candlemon: rect (48, 0) 40 x 23, row 2 (row 0 shares
# entries 0-9 at the few texels it samples there). His face is already an open jagged grin: upper teeth (rows 4-9),
# the black / red inside (10-17), lower teeth (18-22). closed: the lower teeth moved up to meet the upper ones, wax
# below; half: moved up half way. No palette change.
C_DST = (48, 0, 40, 23)


def _cand(original, lift):
    b = _copy(original)
    H = len(b)
    wax = original[1]   # a row of plain wax above the mouth, per column
    for j in range(10, H):
        src = j + lift
        for i in range(len(b[0])):
            b[j][i] = original[src][i] if src < H else (original[j][i] if i < 2 or i > 37 else wax[i])
    for i in range(2, 38):   # the wax under the moved teeth: its shading as above the mouth
        for j in range(H - lift, H):
            b[j][i] = original[min(3, j - (H - lift))][i] if original[min(3, j - (H - lift))][i] in (7, 8) else 8
    return b


def paint_cand(original):
    return {"dst": C_DST, "row": 2, "palette": {},
            "frames": {"closed": _cand(original, 8), "half": _cand(original, 4), "open": _copy(original)}}


# ---------------------------------------------------------------- Apemon: rect (0, 38) 16 x 14, row 4, mirrored about x 0.
# His clenched grimace (a black-outlined bar of teeth, rows 40-43) opens into a roar: the upper teeth stay, a dark red
# mouth (row 4's own 7b2929, f) opens under them with his lower teeth along its bottom, outlined black (6); the lower
# lip and muzzle move down under it. No palette change.
A_DST = (0, 38, 16, 14)


def _apem(original, depth):
    b = _copy(original)
    H, W = len(b), len(b[0])
    RED, BLACK, TOOTH, GAP = 0xF, 0x6, 0x9, 0x3
    top = 43 - 38                     # the interior's first row (index in the rect)
    width = lambda j: 11.6 * math.sqrt(max(0.0, 1 - ((j - top + 0.5) / (depth + 0.8)) ** 4))  # noqa: E731
    for j in range(top, H):
        for i in range(W):
            b[j][i] = original[min(H - 1, j - depth + 1)][i] if j - depth + 1 >= top + 1 else original[top + 1][i]
    for j in range(top, top + depth):
        for i in range(W):
            if i + 0.5 < width(j):
                b[j][i] = RED
                if j >= top + depth - 2 and depth >= 3:   # the lower teeth along the bottom
                    b[j][i] = TOOTH if (i % 3) != 2 else GAP
                if j == top and depth >= 3:
                    b[j][i] = BLACK if i % 3 == 2 else RED
            elif i + 0.5 < width(j) + 1.2:
                b[j][i] = BLACK
    j = top + depth
    if j < H:
        for i in range(W):
            if i + 0.5 < width(j - 1) + 0.6:
                b[j][i] = BLACK
    return b


def paint_apem(original):
    return {"dst": A_DST, "row": 4, "palette": {},
            "frames": {"closed": _copy(original), "half": _apem(original, 2), "open": _apem(original, 5)}}


# ---------------------------------------------------------------- Floramon: rect (232, 28) 16 x 9, row 1. A small open
# mouth under her w-shaped mouth line (x 233-245): dark red, a pink tongue, outlined in her dark brown (1). Row 1 has
# no spare entry: her face's pale greens / gold (2, 3, 4, 5, used only in this rect) are redrawn with the nearest
# yellows (2 -> 6, 3 -> e, 4 -> f, 5 -> c) in every frame, and become dark red, darkest red, pink, dark pink.
F_DST = (232, 28, 16, 9)   # the texels the frames change (her face island is (220, 20) 28 x 23)
F_REMAP = {0x2: 0x6, 0x3: 0xE, 0x4: 0xF, 0x5: 0xC}


def _flor(original, depth):
    b = [[F_REMAP.get(v, v) for v in line] for line in original]
    if not depth:
        return b
    X0, Y0 = F_DST[0], F_DST[1]
    RED, DARKEST, PINK, PINK_LO, LINE = 0x2, 0x3, 0x4, 0x5, 0x1
    cx, top, rx = 239.0, 30.6, 6.2
    inside = lambda x, y: y >= top and ((x - cx) / rx) ** 2 + ((y - top) / depth) ** 2 <= 1.0  # noqa: E731
    for j in range(len(b)):
        for i in range(len(b[0])):
            x, y = X0 + i + 0.5, Y0 + j + 0.5
            if inside(x, y):
                b[j][i] = DARKEST if y < top + 1.2 else RED
                if depth > 3 and abs(x - cx) < 3.6 and y > top + depth - 2.2:
                    b[j][i] = PINK if abs(x - cx) < 2.4 else PINK_LO
    _outline(b, inside, LINE, X0, Y0)
    return b


def paint_flor(original):
    return {"dst": F_DST, "row": 1, "palette": {0x2: (0x8a, 0x18, 0x28), 0x3: (0x48, 0x08, 0x10), 0x4: (0xf0, 0x88, 0x98),
                                                 0x5: (0xc0, 0x50, 0x60)},
            "frames": {"closed": _flor(original, 0), "half": _flor(original, 2.6), "open": _flor(original, 4.8)}}


# ---------------------------------------------------------------- DemiDevimon: rect (48, 64) 24 x 37, row 0, mirrored
# about x 48 (2026-11-19: the user rejected the first design, "demimon mouth doesnt work, teeth looks odd", and approved
# agent N's second, work/out/mouth_jawless_20261119/stills/DEMI_tex_frames_v2.png; ported by agent T from N's draft
# paint_drafts.paint_demi3, which reproduces that still pixel for pixel). The grin itself splits: the lip, the grey
# band and the top half of his teeth stay (rows 64-77, closed under the tips by his dark line), a lens-shaped dark red
# mouth (deepest at the middle, closing at the corners) with a pink tongue opens under them, and a matching lower row
# of teeth (his teeth's lower half and their outline, flipped to point up) drops with the lower lip; the chin below
# moves down with it. closed: his face as built. Row 0 entries 0, 5, 6 (unused) become darkest red, dark red, pink.
D_DST = (48, 64, 24, 37)


def _demi(original, depth):
    o = original
    H, W = len(o), len(o[0])
    LINE, DARKEST, DARK, PINK = 0x1, 0x0, 0x5, 0x6
    teeth_w = 21                  # columns the teeth span (x 48-68); past them the face's edge stays
    cols = []
    for i in range(W):
        col = [o[y - 64][i] for y in range(64, 78)]                 # lip, band, top half of the teeth
        if i < teeth_w:
            d = int(round(depth * (1 - ((i + 0.5) / 21.5) ** 2)))   # this column's depth: a lens
            col.append(LINE)                                         # the upper teeth's tips closed
            for k in range(d):
                col.append(DARKEST if k == 0 else PINK if (depth >= 5 and k >= d - 2 and i < 6) else DARK)
            col += [o[y - 64][i] for y in (83, 82, 81, 80, 79)]      # the lower teeth: outline on top, flipped
            col += [o[y - 64][i] for y in range(84, 101)]            # the chin, moved down
        else:
            col = [o[y][i] for y in range(H)]
        cols.append(col[:H])
    return [[cols[i][j] for i in range(W)] for j in range(H)]


def paint_demi(original):
    return {"dst": D_DST, "row": 0, "palette": {0x0: (0x3c, 0x08, 0x10), 0x5: (0x80, 0x18, 0x28), 0x6: (0xe0, 0x70, 0x84)},
            "frames": {"closed": _copy(original), "half": _demi(original, 3), "open": _demi(original, 7)}}


PAINTERS = {"goma": (G_DST, paint_goma), "mush": (M_DST, paint_mush), "cand": (C_DST, paint_cand),
            "apem": (A_DST, paint_apem), "flor": (F_DST, paint_flor), "demi": (D_DST, paint_demi)}
