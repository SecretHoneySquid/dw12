# DW2 -> DW1 animation conversion: pose decomposition (Euler + scale), a port of DW1's animation engine (anim.c), and a keyframe encoder.
import math
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_mmd as M  # noqa: E402

SCALE = 5.11          # DW2 units per DW1 unit
TURN = 4096           # DW1 angle units per full turn
CH = 9                # channels per bone: sx sy sz rx ry rz tx ty tz

# ---------------------------------------------------------------- pose decomposition


def decompose(m, t):
    """DW2 local matrix (s16, 4096 = 1.0) + translation -> DW1 (scale[3], rot[3] radians, loc[3] DW1 units).
    DW1 builds RotMatrix(Rx*Ry*Rz) then ScaleMatrix (scales columns), so column lengths are the scale."""
    r = [[v / 4096 for v in row] for row in m]
    sc = [math.sqrt(sum(r[i][j] ** 2 for i in range(3))) or 1.0 for j in range(3)]
    n = [[r[i][j] / sc[j] for j in range(3)] for i in range(3)]
    sy = max(-1.0, min(1.0, n[0][2]))
    ry = math.asin(sy)
    if abs(sy) < 0.9999:
        rx = math.atan2(-n[1][2], n[2][2])
        rz = math.atan2(-n[0][1], n[0][0])
    else:  # gimbal lock: put everything into rx
        rz = 0.0
        rx = math.atan2(n[2][1], n[1][1])
    return sc, (rx, ry, rz), [v / SCALE for v in t]


def decompose_f(r, t):
    """Float 3x3 (1.0 = unit) + translation in DW1 units -> one track entry [s3 (4096), rot3 (DW1 units), loc3]."""
    sc, rot, _ = decompose([[v * 4096 for v in row] for row in r], (0, 0, 0))
    return [x * 4096 for x in sc] + [a * TURN / (2 * math.pi) for a in rot] + list(t)


def dw2_track(model, anim_file, index):
    """Per DW2 frame, per DW2 bone: [sx,sy,sz (4096=1), rx,ry,rz (DW1 units, unwrapped), tx,ty,tz]."""
    frames = anim_file.frames(index)
    out = []
    for keys in frames:
        row = []
        for b in range(model.n):
            m, t = anim_file.pose(b, keys[b])
            sc, rot, loc = decompose(m, t)
            row.append([s * 4096 for s in sc] + [a * TURN / (2 * math.pi) for a in rot] + loc)
        out.append(row)
    unwrap_euler(out)
    loops = anim_file.raw[anim_file.anims[index] + len(frames) * model.n] == 0xFE
    return out, loops


def unwrap_euler(out):
    """In place: per bone, make Euler angles continuous across frames (out[f][b][3:6], DW1 units)."""
    half = TURN / 2
    for b in range(len(out[0])):
        for f in range(1, len(out)):
            prev = out[f - 1][b][3:6]
            cur = out[f][b][3:6]
            # R = Rx*Ry*Rz has two Euler solutions: (x, y, z) and (x+180, 180-y, z+180). Take the one nearest
            # the previous frame (after unwrapping), or near +-90 deg pitch the angles flip by ~180 deg per frame.
            best = None
            for cand in (cur, [cur[0] + half, half - cur[1], cur[2] + half]):
                un = [v - round((v - pv) / TURN) * TURN for v, pv in zip(cand, prev)]
                d = sum(abs(v - pv) for v, pv in zip(un, prev))
                if best is None or d < best[0]:
                    best = (d, un)
            out[f][b][3:6] = best[1]


def close_loop(target, chans=range(CH)):
    """In place, for a forever loop (target: per frame, per bone, 9 channels). DW1 stores deltas and its end-of-loop
    jump keeps the pose (anim.c tickAnimation), so a last frame that differs from the first drifts every cycle
    (Infermon's walk: legs 320 units per cycle). A rotation that already matches the first frame (whole turns or
    the other Euler solution, which unwrap_euler can end a loop on) takes the first frame's angles on the last frame;
    any other gap is spread over the cycle as a linear ramp."""
    n = len(target)
    if n < 2:
        return
    first, last = target[0], target[-1]
    for b in range(len(first)):
        r0, r1 = M.rot_matrix(*first[b][3:6]), M.rot_matrix(*last[b][3:6])
        if max(abs(x - y) for p, q in zip(r0, r1) for x, y in zip(p, q)) < 2e-3:
            last[b][3:6] = list(first[b][3:6])
        gap = [last[b][c] - first[b][c] if c in chans else 0 for c in range(CH)]
        if any(abs(g) > 1e-9 for g in gap):
            for f in range(1, n):
                for c in range(CH):
                    target[f][b][c] -= gap[c] * f / (n - 1)


def resample(track, n_out, cyclic):
    """Uniform time-stretch of a DW2 track to n_out DW1 frames (cyclic: last frame equals the first)."""
    n_in = len(track)
    res = []
    for k in range(n_out):
        if cyclic:
            pos = k * n_in / max(1, n_out - 1)
            i0 = int(pos) % n_in
            i1 = (i0 + 1) % n_in
            w = pos - int(pos)
            a, b = track[i0], track[i1]
            if i1 == 0:  # wrap: carry the unwrapped angle continuity across the seam
                b = [[v + (round((a[bi][c] - v) / TURN) * TURN if c in (3, 4, 5) else 0) for c, v in enumerate(bone)]
                     for bi, bone in enumerate(b)]
        else:
            pos = k * (n_in - 1) / max(1, n_out - 1)
            i0 = min(int(pos), n_in - 1)
            i1 = min(i0 + 1, n_in - 1)
            w = pos - i0
            a, b = track[i0], track[i1]
        res.append([[av + (bv - av) * w for av, bv in zip(ab, bb)] for ab, bb in zip(a, b)])
    if cyclic and n_out > 1:
        res[-1] = [[v for v in bone] for bone in res[0]]
    return res


# ---------------------------------------------------------------- DW1 engine port (src/main/anim.c)


def cdiv(a, b):
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b > 0) else -q


def play(blob, bones, ticks=None, keep_root=False, return_timeline=False):
    """Simulate startAnimation + tickAnimation; returns per-tick list of per-bone [s3, r3, l3] for bones 1..n-1
    (bone 0 = root motion, returned when keep_root). Stops when the animation ends or after `ticks` ticks.
    With return_timeline, also return the source frame visited on each simulated tick."""
    w = list(struct.unpack(f"<{len(blob) // 2}H", blob[:len(blob) // 2 * 2]))
    s16 = lambda v: v - 65536 if v > 32767 else v  # noqa: E731
    head = w[0]
    frame_count, has_scale = head & 0x7FFF, bool(head & 0x8000)
    pos = 1
    val = [[4096, 4096, 4096, 0, 0, 0, 0, 0, 0] for _ in range(bones)]
    for b in range(1, bones):
        n = 9 if has_scale else 6
        vals = [s16(x) for x in w[pos:pos + n]]
        pos += n
        val[b] = (vals[:3] if has_scale else [4096] * 3) + vals[-6:]
    mom = [{"reload": [0] * CH, "sub": [0] * CH, "delta": [0] * CH, "counter": [0] * CH, "sign": [0] * CH} for _ in range(bones)]
    frame, loop_end, loop_count, loop_start, flag = 1, 1, 0, pos, True
    out, timeline = [], []
    while flag and (ticks is None or len(out) < ticks):
        tick_frame = frame
        for b in range(bones):  # tickMomentum
            mm = mom[b]
            for j in range(CH):
                if mm["delta"][j] or mm["sub"][j]:
                    v = val[b][j] + mm["delta"][j]
                    if mm["sub"][j]:
                        mm["counter"][j] -= mm["sub"][j]
                        if mm["counter"][j] <= 0:
                            mm["counter"][j] += mm["reload"][j]
                            v += mm["sign"][j]
                    val[b][j] = v
        if w[pos] & 0x1000:
            loop_count = w[pos] & 0xFF
            pos += 1
            loop_start = pos
            loop_end = w[pos] & 0xFFF
        while frame == loop_end:
            op = w[pos] & 0xF000
            if op == 0:
                pos += 1
                while w[pos] & 0x8000:
                    ins, div = w[pos], s16(w[pos + 1])
                    pos += 2
                    mm = mom[ins & 0x3F]
                    for k in range(9):
                        if ins & (0x4000 >> k):
                            value = s16(w[pos])
                            pos += 1
                            mm["delta"][k] = cdiv(value, div)
                            sub = value - mm["delta"][k] * div
                            mm["sub"][k] = sub
                            if sub:
                                mm["sign"][k] = 1 if sub > 0 else -1
                                mm["sub"][k] = abs(sub)
                                mm["reload"][k] = mm["counter"][k] = div
            elif op == 0x1000:
                loop_count = w[pos] & 0xFF
                pos += 1
                loop_start = pos
            elif op == 0x2000:
                if loop_count != 0xFF:
                    loop_count -= 1
                if loop_count == 0:
                    pos += 2
                else:
                    frame = w[pos + 1]
                    pos = loop_start
            elif op == 0x3000:
                pos += 4
            elif op == 0x4000:
                pos += 2
            loop_end = w[pos] & 0xFFF
        out.append([list(v) for v in (val if keep_root else val[1:])])
        timeline.append(tick_frame)
        if frame == frame_count:
            flag = False
        else:
            frame += 1
    return (out, timeline) if return_timeline else out


# ---------------------------------------------------------------- encoder


TOL = {"scale": 40.0, "rot": 6.0, "loc": 1.0}   # max deviation from the linear segment (DW1 units)
MAX_DIV = 30


def _tol(c):
    return TOL["scale"] if c < 3 else TOL["rot"] if c < 6 else TOL["loc"]


def fit_segments(series, channels, n):
    """Greedy piecewise-linear breakpoints for one bone over frames 0..n-1 (all channels share breakpoints)."""
    pts, i = [0], 0
    while i < n - 1:
        best = i + 1
        for j in range(i + 2, min(n, i + MAX_DIV + 1)):
            ok = True
            for c in channels:
                a, b = series[i][c], series[j][c]
                for k in range(i + 1, j):
                    if abs(series[k][c] - (a + (b - a) * (k - i) / (j - i))) > _tol(c):
                        ok = False
                        break
                if not ok:
                    break
            if not ok:
                break
            best = j
        pts.append(best)
        i = best
    return pts


def _partitions(channels):
    """Candidate channel groupings for shared breakpoints: each alone, scale/rot/loc groups, everything together."""
    by_kind = [[c for c in channels if c // 3 == k] for k in range(3)]
    return [[[c] for c in channels], [g for g in by_kind if g], [list(channels)]]


def _bone_groups(series, part, n, looped):
    """{(start frame, length): [(channel, delta)]} for one bone; records sharing start and length merge."""
    groups = {}
    for chans in part:
        pts = fit_segments(series, chans, n)
        for c in chans:
            cur = int(round(series[0][c]))
            segs = []
            for s0, e0 in zip(pts, pts[1:]):
                v = int(round(series[e0][c])) - cur
                cur += v
                segs.append((s0, e0 - s0, v))
            # a segment is emitted when it moves or must stop the previous one. One-shots need no final stop
            # (the engine stops at frame_count); loops replay frame 1, so its "previous" is the last segment.
            for k, (s0, div, v) in enumerate(segs):
                prev = segs[k - 1][2] if k else (segs[-1][2] if looped else 0)
                if v or prev:
                    groups.setdefault((s0, div), []).append((c, v))
    return groups


def encode(target, has_scale, frame_count, looped, root_records=(), extra_ops=(), root_track=None):
    """Build a DW1 animation blob. target: per frame (0..frame_count-1) per bone (1..n-1) 9 channels.
    root_records: [(frame, record)] for bone 0 (template root motion); extra_ops: [(frame, op tuple)] e.g. sounds.
    root_track, when given, is a per-frame track for bone 0 and replaces root_records."""
    n_bones = len(target[0])
    channels = list(range(9)) if has_scale else list(range(3, 9))
    init = [[int(round(v)) for v in target[0][b]] for b in range(n_bones)]
    words = [(frame_count & 0x7FFF) | (0x8000 if has_scale else 0)]
    for b in range(n_bones):
        vals = init[b] if has_scale else init[b][3:]
        words += [int(v) & 0xFFFF for v in vals]  # two's complement s16
    by_frame = {}
    for b in range(n_bones):
        series = [[target[f][b][c] for c in range(9)] for f in range(frame_count)]
        # channels in one partition group share breakpoints (fewer, wider records); try a few and keep the smallest
        best = None
        for part in _partitions(channels):
            groups = _bone_groups(series, part, frame_count, looped)
            cost = sum(4 + 2 * len(ch) for ch in groups.values())
            if best is None or cost < best[0]:
                best = (cost, groups)
        for (s0, div), chans in sorted(best[1].items()):
            chans.sort()
            ins = 0x8000 | (b + 1)
            for c, _ in chans:
                ins |= 0x4000 >> c
            by_frame.setdefault(s0 + 1, []).append([ins, div] + [(v + 65536) % 65536 for _, v in chans])
    for f, rec in root_records:
        by_frame.setdefault(f, []).append(list(rec))
    if root_track is not None:
        series = [[root_track[f][c] for c in range(9)] for f in range(frame_count)]
        best = None
        for part in _partitions(channels):
            groups = _bone_groups(series, part, frame_count, looped)
            cost = sum(4 + 2 * len(ch) for ch in groups.values())
            if best is None or cost < best[0]:
                best = (cost, groups)
        for (s0, div), chans in sorted(best[1].items()):
            chans.sort()
            ins = 0x8000
            for c, _ in chans:
                ins |= 0x4000 >> c
            by_frame.setdefault(s0 + 1, []).append([ins, div] + [(v + 65536) % 65536 for _, v in chans])
    extras = {}
    for f, op in extra_ops:
        extras.setdefault(f, []).append(op)
    if looped:
        words.append(0x10FF)
    for f in sorted(set(by_frame) | set(extras)):
        if f < 1 or f > frame_count:
            continue
        if f in by_frame:
            words.append(f & 0xFFF)
            for rec in by_frame[f]:
                words += rec
        for op in extras.get(f, []):
            words += [op[1]] + list(op[2:])
    if looped:
        words += [0x2000 | frame_count, 1]
    words.append(0)  # stream terminator, as in retail
    return struct.pack(f"<{len(words)}H", *[x & 0xFFFF for x in words])


def max_error(blob, target, n_bones_total):
    sim = play(blob, n_bones_total, ticks=len(target))
    worst = [0.0, 0.0, 0.0]
    for f, frame in enumerate(sim):
        for b, vals in enumerate(frame):
            for c in range(9):
                d = abs(vals[c] - target[f][b][c])
                k = 0 if c < 3 else 1 if c < 6 else 2
                if c >= 3 and c < 6:
                    d = abs((d + TURN / 2) % TURN - TURN / 2)
                worst[k] = max(worst[k], d)
    return {"scale": worst[0], "rot": worst[1], "loc": worst[2], "ticks": len(sim)}
