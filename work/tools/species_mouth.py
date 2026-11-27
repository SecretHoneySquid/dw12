# The jaw's motion in every animation slot of an added species with a separate jaw part (species.json "mouth";
# 2026-11-19, the user: "the mouths of all models are very stiff"). dw1_new_species.py runs it on each slot's final
# frames before encoding (template slots, the species' own DW2 / glTF clips, slot_frames files), and
# species_slot_splice.py runs it on a frames file it splices in, from the build JSON's "mouth" record.
#
# The jaw opens about its own local X axis (every jaw of the DW2 / glTF species does, with ry and rz at 0), so a mouth
# is one number per tick, its opening: 0 = shut (species.json "shut", the rx of the closed mouth), 1 = wide (rx = shut
# + "wide", a full roar). Each slot gets a curve by what the Digimon does in it (CLASS below; species.json "slots" can
# move a slot to another class or leave it "off"):
#   rest   idles, walks, training, script loops: shut. A clip of the species' own whose jaw moves (a DW2 idle that
#          breathes or gapes) keeps that motion scaled down to a breath (at most 0.1) from shut.
#   eat    0x08: opens to the food, bites on the tick the game takes it away (partner.c: animFrame 11 of slot 8), then
#          chomps that close on the slot's eating sound cues (or every 7 ticks when it has none).
#   happy  0x05 / 0x0B: open, with laughing beats around its voice cues.
#   sad    0x07: a little open, more on its whine.
#   protest 0x0C / 0x0D / 0x13 / 0x19: open on each voice cue (scolded, refusing, grumbling).
#   pant   0x0E-0x12 (sick, tired... condition loops): panting, a whole number of breaths a loop (about 14 ticks).
#   sleep  0x09, block 0x25: shut (clenched), nothing else.
#   stun   0x22: hanging open, swaying a little.
#   hit    0x28 / 0x29: open on the impact, then closing.
#   roar   wide on the cry (the first bank-4 voice cue).
#   cheer  praise 0x0B and victory 0x2A: a roar on the first cry, then laughing beats to the last. One class for both:
#          most DW2 species play one clip in the two slots, which then stay one stored animation (a separate praise
#          and victory cost Veemon a whole 2.7 KB animation, over the PS1 budget).
#   faint  0x2B: open as he falls, then slack (0.3 open; its last ticks end exactly there).  getup 0x15 / 0x2C:
#          from slack to shut (no jaw pop between the two).
#   tech   0x2E+: open on the shout: the cry's tick, else the clip's fastest moment (its strike).
# On top, everywhere but sleep and block: open around every voice cue (sound op bank 4, the Digimon's cries, 0.85;
# bank 3, its voices, 0.5). A clip of the species' own (or a template slot whose jaw the retarget already turns
# cleanly, e.g. Megadramon's carried by jaw_by_dw2) keeps its motion where it opens on its own: a slot whose existing
# mouth opens to at least 0.35 keeps it as it is (plus the voice cues) in eat / happy / sad / protest, and takes the
# larger of it and the curve elsewhere. One-shots ease in from and out to shut over 3 ticks (not the faint's slack end
# or the get-up's slack start); loops end where they start.
# The curves are piecewise linear with few corners (Douglas-Peucker, SIMPLIFY), so the encoder needs few keys for them
# (the PS1 budget).
import math

import dw1_anim as A
import dw1_mmd as M

CLASS = {0x05: "happy", 0x0B: "cheer", 0x07: "sad", 0x08: "eat", 0x09: "sleep", 0x0C: "protest", 0x0D: "protest",
         0x13: "protest", 0x19: "protest", 0x0E: "pant", 0x0F: "pant", 0x10: "pant", 0x11: "pant", 0x12: "pant",
         0x22: "stun", 0x25: "block", 0x28: "hit", 0x29: "hit", 0x2A: "cheer", 0x2B: "faint", 0x15: "getup",
         0x2C: "getup"}
BITE = 10        # eat: the tick (0-based) of animFrame 11, when partner.c removes the food
STRONG = 0.35    # an existing mouth that opens this far is kept as it is (eat / happy / sad / protest)
MOVES = 0.08     # an existing mouth that moves less than this is a held pose: ignored
VOICE = {4: (0.85, 3, 5, 5), 3: (0.5, 2, 3, 4)}   # bank: (opening, ticks up, held, down)
SIMPLIFY = 0.03  # corners of the opening curve kept within this (of "wide"; species.json "mouth" "simplify")
SLACK = 0.3      # the faint's last opening and the get-up's first
LAST = None      # the last apply()'s summary (the builder logs it for frames-file slots)


def resolve(cfg, final_skel, first_tech=0x2E):
    """species.json "mouth" -> the record the pass uses (final bone ids): {"jaw", "ref", "shut", "wide", "slots",
    "first_tech"}; "jaw_object" / "ref_object" name the bones by mesh object (bone ids move with tech anchors);
    "template_jaw": true keeps the jaw turn a template slot's retarget gives it (Agumon's jaw drives Veemon's; jaw_by_dw2
    carries Megadramon's into Magnadramon's); "simplify": the curve's corner tolerance (SIMPLIFY). The
    jaw opens against "ref", its parent by default, or a sibling (Crabmon's mouth floor and face both hang from the
    root): then the jaw follows the ref's turn and place, as at idle."""
    def bone(key):
        if f"{key}_object" in cfg:
            return next(i for i, (o, _) in enumerate(final_skel) if o == cfg[f"{key}_object"])
        return int(cfg[key])
    jaw = bone("jaw")
    ref = bone("ref") if ("ref" in cfg or "ref_object" in cfg) else final_skel[jaw][1]
    if ref != final_skel[jaw][1] and final_skel[ref][1] != final_skel[jaw][1]:
        raise SystemExit(f"mouth: ref b{ref} is neither the jaw b{jaw}'s parent nor its sibling")
    out = {"jaw": jaw, "ref": ref, "shut": float(cfg["shut"]), "wide": float(cfg["wide"]),
           "slots": dict(cfg.get("slots", {})), "first_tech": int(first_tech)}
    for k in ("template_jaw", "simplify"):
        if k in cfg:
            out[k] = cfg[k]
    return out


def _sibling(mouth, final_skel):
    return final_skel is not None and final_skel[mouth["jaw"]][1] != mouth["ref"]


def _rel(fr, mouth):
    """The jaw's turn against its ref (sibling mode): (euler [rx, ry, rz], offset of its origin in the ref's frame)."""
    j, r = fr[mouth["jaw"] - 1], fr[mouth["ref"] - 1]
    rr, rj = M.rot_matrix(*r[3:6]), M.rot_matrix(*j[3:6])
    rel = [[sum(rr[k][i] * rj[k][c] for k in range(3)) for c in range(3)] for i in range(3)]
    d = [j[6 + k] - r[6 + k] for k in range(3)]
    off = [sum(rr[k][i] * d[k] for k in range(3)) for i in range(3)]
    return A.decompose_f(rel, (0, 0, 0))[3:6], off


def bind(mouth, frame0, final_skel):
    """The jaw's other two angles (and, against a sibling, its offset) from the idle's first frame: kept every tick."""
    if "ryz" in mouth:
        return
    if _sibling(mouth, final_skel):
        e, off = _rel(frame0, mouth)
        mouth["ryz"], mouth["off"], mouth["sibling"] = [e[1], e[2]], off, True
    else:
        mouth["ryz"] = list(frame0[mouth["jaw"] - 1][4:6])


def _pw(n, pts):
    """Piecewise linear through (tick, value) corners; flat before the first and after the last."""
    pts = sorted(pts)
    out = []
    for t in range(n):
        if t <= pts[0][0]:
            out.append(pts[0][1])
            continue
        if t >= pts[-1][0]:
            out.append(pts[-1][1])
            continue
        for (t0, v0), (t1, v1) in zip(pts, pts[1:]):
            if t0 <= t <= t1:
                out.append(v0 if t1 == t0 else v0 + (v1 - v0) * (t - t0) / (t1 - t0))
                break
    return out


def _pulse(n, c, a, up, hold, down):
    return _pw(n, [(c - up, 0.0), (c, a), (c + hold, a), (c + hold + down, 0.0)])


def simplify(vals, tol):
    """Douglas-Peucker on a per-tick curve: the fewest corners within `tol` (the encoder then needs about one key a
    corner; a kept DW2 mouth is smooth and would cost a key every few ticks)."""
    n = len(vals)
    if n < 3 or tol <= 0:
        return list(vals)
    keep = {0, n - 1}
    stack = [(0, n - 1)]
    while stack:
        a, b = stack.pop()
        worst, at = 0.0, None
        for t in range(a + 1, b):
            d = abs(vals[t] - (vals[a] + (vals[b] - vals[a]) * (t - a) / (b - a)))
            if d > worst:
                worst, at = d, t
        if at is not None and worst > tol:
            keep.add(at)
            stack += [(a, at), (at, b)]
    k = sorted(keep)
    return _pw(n, [(t, vals[t]) for t in k])


def _max(*curves):
    return [max(v) for v in zip(*curves)]


def _voices(sounds):
    """[(tick, bank, note)] of the slot's sound cues (frames 1-based in the ops: tick = frame - 1)."""
    out = []
    for f, op in sounds:
        v = op[2] if len(op) > 2 else 0
        out.append((max(0, int(f) - 1), (v >> 8) & 0xFF, v & 0xFF))
    return sorted(out)


def _strike(frames, skel):
    """The clip's fastest moment (summed joint travel), before its last 15 %."""
    js = []
    for fr in frames:
        pose = [((0, 0, 0), (0, 0, 0), (4096, 4096, 4096))] + [(tuple(v[3:6]), tuple(v[6:9]), tuple(v[0:3])) for v in fr]
        js.append([t for _, t in M.world_matrices(skel, pose)])
    sp = [0.0] + [sum(sum((a - b) ** 2 for a, b in zip(p1, p0)) ** 0.5 for p1, p0 in zip(js[f], js[f - 1]))
                  for f in range(1, len(js))]
    upto = max(2, int(len(sp) * 0.85))
    return max(range(upto), key=sp.__getitem__)


def curve(cls, n, sounds, looped, own=None, frames=None, skel=None, first_tech=0x2E, slot=0):
    """The opening per tick (0 shut .. 1 wide) for a slot of class `cls`; `own`: the slot's existing opening per tick
    (None: none worth keeping)."""
    z = [0.0] * n
    if cls in ("sleep", "block", "off"):
        return z
    cues = _voices(sounds)
    voice = [c for c in cues if c[1] in VOICE]
    vo = _max(z, *[_pulse(n, t, *VOICE[b]) for t, b, _ in voice]) if voice else z
    strong = own is not None and max(own) >= STRONG
    base = own if own is not None else z
    if cls == "rest" or cls == "getup":
        calm = z
        if own is not None:
            lo, hi = min(own), max(own)
            amp = min(0.1, 0.25 * (hi - lo))
            calm = [amp * (v - lo) / (hi - lo or 1) for v in own]
        rec = _pw(n, [(0, SLACK), (8, 0.0)]) if cls == "getup" else z
        return _max(calm, rec, vo)
    if cls == "eat":
        b = min(BITE, n - 3)
        pts = [(max(0, b - 8), 0.0), (b - 3, 0.55), (b - 1, 0.55), (b, 0.03)]
        chews = [t for t, bank, _ in cues if bank not in VOICE and b + 4 <= t <= n - 3]
        if not chews:
            chews = [t for t in (b + 8, b + 15, b + 22) if t <= n - 6]
        last = b
        for c in chews:
            if c - 4 <= last:
                continue
            pts += [(c - 4, 0.03), (c - 2, 0.32), (c, 0.03)]
            last = c
        pts.append((min(n - 1, last + 3), 0.0))
        rec = _pw(n, pts)
        return _max(base, vo) if strong else _max(rec, base, vo)
    if cls == "happy":
        vt = [t for t, _, _ in voice]
        w0, w1 = (vt[0] - 2, vt[-1] + 10) if vt else (round(0.2 * n), round(0.75 * n))
        w0, w1 = max(3, w0), min(n - 5, w1, max(3, w0) + 32)
        pts, k = [(w0 - 3, 0.0)], 0
        t = w0
        while t <= w1:
            pts.append((t, 0.65 if k % 2 == 0 else 0.3))
            t += 4
            k += 1
        pts.append((min(n - 1, pts[-1][0] + 4), 0.0))
        rec = _pw(n, pts) if w1 > w0 else z
        return _max(base, vo) if strong else _max(rec, base, vo)
    if cls == "sad":
        a, b = round(0.15 * n), round(0.85 * n)
        rec = _pw(n, [(a, 0.0), (a + 4, 0.15), (b - 4, 0.15), (b, 0.0)]) if b - a > 8 else z
        return _max(base, vo) if strong else _max(rec, base, vo)
    if cls == "protest":
        ts = [t for t, _, _ in voice] or [round(0.3 * n), round(0.6 * n)]
        rec = _max(z, *[_pulse(n, t, 0.7, 2, 4, 4) for t in ts])
        return _max(base, vo) if strong else _max(rec, base, vo)
    if cls == "pant":
        k = max(1, round((n - 1) / 14))
        p = (n - 1) / k
        rec = _pw(n, [(i * p / 2, 0.15 if i % 2 == 0 else 0.4) for i in range(2 * k + 1)])
        return _max(rec, base, vo)
    if cls == "stun":
        rec = _pw(n, [(0, 0.45), ((n - 1) / 2, 0.55), (n - 1, 0.45)])
        return _max(rec, base, vo)
    if cls == "hit":
        s = min(1.0, (n - 1) / 20)
        rec = _pw(n, [(0, 0.0), (2 * s, 0.6), (6 * s, 0.6), (13 * s, 0.2), (20 * s, 0.0)])
        return _max(rec, base, vo)
    if cls in ("roar", "cheer"):
        c4 = [t for t, bank, _ in voice if bank == 4] or [t for t, _, _ in voice] or [round(0.3 * n)]
        c = max(4, c4[0])
        rec = _pw(n, [(c - 4, 0.0), (c - 1, 0.95), (c + 7, 0.9), (c + 11, 0.45), (c + 15, 0.0)])
        if cls == "cheer":   # laughing beats after the roar, to the last cry
            w0, w1 = c + 11, min(n - 5, max(c4[-1] + 8, c + 19))
            if w1 > w0 + 3:
                pts, k, tt = [(w0, 0.45)], 1, w0 + 4
                while tt <= w1:
                    pts.append((tt, 0.65 if k % 2 == 0 else 0.3))
                    tt += 4
                    k += 1
                pts.append((min(n - 1, pts[-1][0] + 4), 0.0))
                rec = _max(rec, [v if t_ >= w0 else 0.0 for t_, v in enumerate(_pw(n, pts))])
        return _max(rec, base, vo)
    if cls == "faint":
        rec = _pw(n, [(0, 0.0), (3, 0.65), (8, 0.6), (15, SLACK)])
        return _max(rec, base, vo)
    if cls == "tech":
        if strong:
            return _max(base, vo)
        c4 = [t for t, bank, _ in voice if bank == 4]
        c = c4[0] if c4 else (_strike(frames, skel) if frames is not None and skel is not None else round(0.4 * n))
        rec = _pulse(n, c, 0.8, 4, 5, 6)
        return _max(rec, base, vo)
    raise SystemExit(f"mouth: unknown class {cls!r}")


def classify(mouth, slot):
    over = mouth.get("slots", {}).get(f"{slot:#04x}")
    if over:
        return over
    if slot >= mouth.get("first_tech", 0x2E):
        return "tech"
    return CLASS.get(slot, "rest")


def apply(frames, mouth, slot, sounds, looped, own=True, final_skel=None, cls=None, existing_ok=True):
    """The jaw of `mouth` per frame (final bone order, bones 1..n-1, 9 channels), in place on new per-bone lists (the
    callers' cached frames keep theirs). `own`: the slot's frames are the species' own (a DW2 / glTF clip, a frames
    file), so its jaw's absolute opening counts; else (a retarget of the template) only its turn from the first
    frame, and only where it stays on the hinge. `cls`: the class to use instead of the slot's own (the builder gives
    a slot that plays the same frames as an earlier one that slot's class, so the two stay one stored animation).
    `existing_ok` False: the slot's jaw motion is not worth keeping (a template retarget moves the jaw as whatever
    template bone the mapping gave it: Tapirmon's spun 369 degrees in a hit; only a species with "template_jaw", whose
    template's own jaw drives it, keeps it).
    Returns a summary for the build log."""
    global LAST
    n, j = len(frames), mouth["jaw"]
    if n == 0:
        return None
    bind(mouth, frames[0], final_skel)
    cls = cls or classify(mouth, slot)
    if cls == "off":
        LAST = {"class": "off"}
        return LAST
    shut, wide, ryz = mouth["shut"], mouth["wide"], mouth["ryz"]
    sib = mouth.get("sibling", False)
    # the existing opening
    rows = [_rel(fr, mouth)[0] if sib else fr[j - 1][3:6] for fr in frames]
    clean = all(abs((r[1] - ryz[0] + 2048) % 4096 - 2048) < 34 and abs((r[2] - ryz[1] + 2048) % 4096 - 2048) < 34
                for r in rows)
    zero = shut if own else rows[0][0]
    ex = [max(0.0, min(2.0, (r[0] - zero) / wide)) for r in rows]   # a kept DW2 cast may open past "wide"
    existing = ex if existing_ok and clean and max(ex) - min(ex) >= MOVES else None
    op = curve(cls, n, sounds, looped, existing, frames, final_skel, mouth.get("first_tech", 0x2E), slot)
    op = simplify([max(0.0, min(2.0, v)) for v in op], float(mouth.get("simplify", SIMPLIFY)))
    if looped and n > 1 and abs(op[-1] - op[0]) > 1e-6:
        gap = op[-1] - op[0]
        op = [max(0.0, v - gap * t / (n - 1)) for t, v in enumerate(op)]
        op[-1] = op[0]
    elif not looped and n > 6:
        if cls != "getup":
            for t in range(min(3, n)):
                op[t] *= t / 3
        end = SLACK if cls == "faint" else 0.0   # the faint ends exactly slack, where the get-up starts (no pop)
        for t in range(min(3, n)):
            op[n - 1 - t] = end + (op[n - 1 - t] - end) * t / 3
    for fr, v in zip(frames, op):
        rx = shut + wide * v
        if sib:
            r = fr[mouth["ref"] - 1]
            rr = M.rot_matrix(*r[3:6])
            rel = M.rot_matrix(rx, ryz[0], ryz[1])
            rj = [[sum(rr[i][k] * rel[k][c] for k in range(3)) for c in range(3)] for i in range(3)]
            t = [r[6 + i] + sum(rr[i][k] * mouth["off"][k] for k in range(3)) for i in range(3)]
            e = A.decompose_f(rj, t)
            fr[j - 1] = list(fr[j - 1][:3]) + list(e[3:6]) + list(t)
        else:
            fr[j - 1] = list(fr[j - 1][:3]) + [rx, ryz[0], ryz[1]] + list(fr[j - 1][6:9])
    if sib:
        A.unwrap_euler([[fr[j - 1]] for fr in frames])
    deg = 360.0 * abs(wide) / 4096
    LAST = {"class": cls, "open_deg": [round(min(op) * deg, 1), round(max(op) * deg, 1)], "kept": existing is not None}
    return LAST
