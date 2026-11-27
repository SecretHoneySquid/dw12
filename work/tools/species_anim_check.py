# Checks every animation slot of the built new species against its retail template by measurement (DW1 engine port): missing slots and frame waits, decoding, frozen motion and still heads, pops and loop seams, sinking / floating, root motion and sliding, stream garbage; writes report.md + metrics.json.
#   python -P -E species_anim_check.py <games/dw1> <work/dw1/disks/us> <work/species/species.json> <work/out/species> <out dir> [--only STEM,...] [--veed work/out/mods/g1/VEED.MMD] [--verdicts verdicts.json] [--sheets | --sheet-slots STEM:0xNN,...] [--sheet-dir DIR] [--review-dir DIR] | --calibrate TYPE,...
import json
import math
import re
import struct
import sys
from datetime import datetime
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dw1_anim as A  # noqa: E402
import dw1_mmd as M  # noqa: E402

# ------------------------------------------------------------------ what the game plays (games/dw1, read 2026-11-15)
# meaning, who, wait: "loop" = must loop for ever, "end" = the code waits for its end, "frameN" = waits on frame N
SLOT_INFO = {
    0x00: ("idle", "field", "loop"), 0x01: ("weak idle (sleepy/tired/sick)", "field", "loop"),
    0x02: ("walk", "field", "loop"), 0x03: ("weak walk", "field", "loop"), 0x04: ("run", "field", "loop"),
    0x05: ("happy emote", "care", "end"), 0x06: ("(no Digimon use)", "other", None),
    0x07: ("unhappy emote", "care", "end"), 0x08: ("eat", "care", "frame15"), 0x09: ("sleep / lie down", "care", "frame6"),
    0x0A: ("poop", "care", "end"), 0x0B: ("praise / joy / evolved", "care", "end"), 0x0C: ("scold / ashamed", "care", "end"),
    0x0D: ("refuse food", "care", "end"), 0x0E: ("sick / injured", "care", "end"), 0x0F: ("hungry", "care", "end"),
    0x10: ("needs toilet", "care", "end"), 0x11: ("sleepy", "care", "end"), 0x12: ("tired / end of training", "care", "end"),
    0x13: ("unhappy mood / battle senile", "care", "end"), 0x14: ("script gesture", "script", None),
    0x15: ("script gesture", "script", None), 0x16: ("brains training (listen)", "training", None),
    0x17: ("script gesture", "script", None), 0x18: ("script gesture", "script", None),
    0x19: ("scold (flagged)", "care", "end"), 0x1A: ("script gesture", "script", None),
    0x1B: ("HP training push", "training", "loop"), 0x1C: ("rebirth hatch / script", "script", None),
    0x1D: ("script gesture", "script", None), 0x1E: ("script gesture", "script", None),
    0x1F: ("script gesture", "script", None), 0x20: ("script gesture", "script", None),
    0x21: ("battle idle", "battle", "loop"), 0x22: ("weak battle idle / stun", "battle", "loop"),
    0x23: ("slow battle walk", "battle", "loop"), 0x24: ("battle run / entry / flee", "battle", "loop"),
    0x25: ("block", "battle", "end"), 0x26: ("(unused)", "other", None), 0x27: ("(unused)", "other", None),
    0x28: ("hit from front", "battle", "end"), 0x29: ("hit from back", "battle", "end"),
    0x2A: ("victory", "battle", "end"), 0x2B: ("faint", "battle", "end"), 0x2C: ("get up / revive", "battle", "end"),
    0x2D: ("(unused)", "other", None),
}
LOCO = {0x02, 0x03, 0x04, 0x23, 0x24}
# loops the game leaves running (idles, walks, condition moods, battle stances, HP training); praise / scold loops
# (0x0B / 0x0C / 0x19) get loopCount 1 (partner.c) and end after the current cycle
LOOP_ONCE = {0x0B, 0x0C, 0x19}   # partner.c:398 sets loopCount 255 -> 1: intro, the current cycle, the rest
LONG_LOOPS = {0x00, 0x01, 0x02, 0x03, 0x04, 0x0E, 0x0F, 0x10, 0x11, 0x12, 0x13, 0x1B, 0x21, 0x22, 0x23, 0x24}
FIELD_HOME, BATTLE_HOME = 0x00, 0x21
TECH0 = 0x2E

# ------------------------------------------------------------------ thresholds (calibrated on the retail templates)
T_FROZEN = 0.02        # largest joint travel from the first tick, share of height: below = frozen
T_WEAK_RATIO = 0.30    # ours / template's travel, together with T_WEAK_ABS: weak
T_WEAK_ABS = 0.08
T_ACTIVE = 0.003       # a tick moves when some vertex moves more than this share of height
T_HEAD_TILT = 25.0     # degrees the template's head must tilt before a still head counts
T_HEAD_RATIO = 0.30
T_SPIKE = 0.06         # a one-tick pop: a vertex step over this share of height ...
T_SPIKE_K = 4.0        # ... and this many times the steps around it
T_SINK_ABS, T_SINK_REL = 8.0, 0.03     # units / share of height beyond the template's own
T_FLOAT_GAP = 0.05     # lowest point this share of height above the floor = airborne
T_DRIFT_ABS, T_DRIFT_REL = 25.0, 0.04  # loop drift per cycle
T_SLIDE_ABS, T_SLIDE_REL = 40.0, 0.15  # root travel / contact slide in slots that should stay put
T_SPEED = (0.70, 1.40)  # locomotion speed vs the template
T_GAP = 0.15            # start / end pose gap vs the home idle beyond the template's own (share of height)
T_STRETCH = 0.10        # bone offset change beyond the template's own (share of height)
T_LEN = (0.6, 1.67)     # one-shot length vs the template's where the game waits for the end


# ------------------------------------------------------------------ models

def rot_np(r):
    """Vectorized M.rot_matrix: r (..., 3) DW1 angles -> (..., 3, 3), R = Rx * Ry * Rz."""
    a = r * (2 * math.pi / 4096)
    sx, sy, sz = np.sin(a[..., 0]), np.sin(a[..., 1]), np.sin(a[..., 2])
    cx, cy, cz = np.cos(a[..., 0]), np.cos(a[..., 1]), np.cos(a[..., 2])
    m = np.empty(r.shape[:-1] + (3, 3))
    m[..., 0, 0], m[..., 0, 1], m[..., 0, 2] = cz * cy, -sz * cy, sy
    m[..., 1, 0], m[..., 1, 1], m[..., 1, 2] = sz * cx + cz * sy * sx, cz * cx - sz * sy * sx, -cy * sx
    m[..., 2, 0], m[..., 2, 1], m[..., 2, 2] = sz * sx - cz * sy * cx, cz * sx + sz * sy * cx, cy * cx
    return m


def angle_np(ra, rb):
    """Angle (degrees) between rotation stacks (..., 3, 3) (scale removed first)."""
    def norm(r):
        return r / np.maximum(np.linalg.norm(r, axis=-2, keepdims=True), 1e-9)
    tr = np.einsum("...ij,...ij->...", norm(ra), norm(rb))
    return np.degrees(np.arccos(np.clip((tr - 1) / 2, -1, 1)))


class Model:
    def __init__(self, label, mmd, skel, nb, extra=None):
        self.label, self.mmd, self.skel, self.nb = label, mmd, [tuple(x) for x in skel], nb
        self.extra = extra or {}
        self.verts = {}
        for b, (o, _) in enumerate(self.skel):
            if 0 <= o < len(mmd.tmd.objects):
                ob = mmd.tmd.objects[o]
                v = np.array([struct.unpack_from("<3h", mmd.tmd.vpool, (ob["v_index"] + j) * 8) for j in range(ob["nv"])], float)
                if len(v):
                    self.verts[b] = v
        self.mesh_bones = sorted(self.verts)
        self.vbone = np.concatenate([[b] * len(vs) for b, vs in self.verts.items()]).astype(int)
        self.order, placed = [], {-1}
        while len(self.order) < len(self.skel):
            n0 = len(self.order)
            for b, (_, p) in enumerate(self.skel):
                if b not in self.order and (p in placed or b == 0):
                    self.order.append(b)
                    placed.add(b)
            if len(self.order) == n0:
                raise ValueError(f"{label}: skeleton has a cycle")
        self.cache = {}
        idle = self.clip(0x00)
        self.height = float(max(1.0, -idle["local"][0][:, 1].min()))
        j0 = idle["joints"][0]
        nv = [len(self.verts.get(b, ())) for b in range(len(self.skel))]
        top = [b for b in self.mesh_bones if j0[b][1] / self.height < -0.45]
        self.head = max(top, key=lambda b: nv[b]) if top else None
        rest = [b for b in self.mesh_bones if b != self.head]
        self.torso = max(rest, key=lambda b: nv[b]) if rest else None

    def blob(self, slot):
        t = self.mmd.anim.table
        return self.mmd.anim.anims[t[slot]] if slot < len(t) and t[slot] is not None else None

    def clip(self, slot, cap=900):
        if slot in self.cache:
            return self.cache[slot]
        blob = self.blob(slot)
        if blob is None:
            return None
        a = M.decode_anim(blob, self.nb)
        fc = a["head"] & 0x7FFF
        ends = [o for o in a["ops"] if o[0] == "endloop"]
        loops = [o for o in a["ops"] if o[0] == "loop"]
        if slot in LOOP_ONCE and any(o[1] & 0xFF == 0xFF for o in loops):
            # as the praise / scold code plays it: the forever loop's count set to 1 (one pass, then on to the end)
            w = bytearray(blob)
            words = struct.unpack(f"<{len(blob) // 2}H", blob[:len(blob) // 2 * 2])
            per = 9 if words[0] & 0x8000 else 6
            pos = 1 + (self.nb - 1) * per
            for op in a["ops"]:
                if op[0] == "loop" and op[1] & 0xFF == 0xFF:
                    break
                pos += {"key": 1 + sum(2 + len(r[2]) for r in op[2]) if op[0] == "key" else 0, "endloop": 2,
                        "texmove": 4, "sound": 2}[op[0]]
            assert words[pos] & 0xF0FF == 0x10FF, (self.label, hex(slot))
            struct.pack_into("<H", w, pos * 2, 0x1001)
            blob = bytes(w)
            a = M.decode_anim(blob, self.nb)
            loops = [o for o in a["ops"] if o[0] == "loop"]
        forever = any(o[1] & 0xFF == 0xFF for o in loops) and bool(ends)
        period, cyc0 = None, 0
        if forever:
            e = ends[-1]
            period = max(1, (e[1] & 0xFFF) - e[2])   # ticks a cycle: endloop frame F jumps back to frame e[2]
            cyc0 = max(0, e[2] - 1)                   # the tick on which the cycle starts (frame e[2])
            ticks = min(cap, (e[1] & 0xFFF) + 2 * period + 1)
        else:
            ticks = cap
        sim = A.play(blob, self.nb, ticks=ticks, keep_root=True)
        v = np.array(sim, float)                       # (T, nb, 9)
        T = len(v)
        R = rot_np(v[..., 3:6]) * (v[..., None, 0:3] / 4096.0)   # columns scaled, as ScaleMatrix
        L = v[..., 6:9]
        WR = np.zeros((T, self.nb, 3, 3))
        WT = np.zeros((T, self.nb, 3))
        WR[:, 0] = np.eye(3)
        for b in self.order:
            if b == 0:
                continue
            p = self.skel[b][1]
            if p < 0:
                WR[:, b], WT[:, b] = R[:, b], L[:, b]
            else:
                WR[:, b] = WR[:, p] @ R[:, b]
                WT[:, b] = np.einsum("tij,tj->ti", WR[:, p], L[:, b]) + WT[:, p]
        # entity: posData[0] takes the root's turn and scale; root offsets move it through its own matrix
        RE = rot_np(v[:, 0, 3:6]) * (v[:, 0, None, 0:3] / 4096.0)
        step = np.diff(v[:, 0, 6:9], axis=0, prepend=v[:1, 0, 6:9])
        if slot in (0x23, 0x24):
            step[:, 0] = 0
        pos = np.cumsum(np.einsum("tij,tj->ti", RE, step), axis=0)
        body = np.concatenate([np.einsum("tij,vj->tvi", WR[:, b], vs) + WT[:, b, None, :] for b, vs in self.verts.items()], 1)
        world = np.einsum("tij,tvj->tvi", RE, body) + pos[:, None, :]
        # "local": the model turned by the root (a whole-body tilt or spin is motion) but not moved by it
        RN = RE / np.maximum(np.linalg.norm(RE, axis=1, keepdims=True), 1e-9)
        local = np.einsum("tij,tvj->tvi", RN, body)
        c = {"slot": slot, "blob": blob, "dec": a, "fc": fc, "forever": forever, "period": period, "cyc0": cyc0,
             "ticks": T, "ended": (not forever) and T < cap, "vals": v, "R": R, "WR": RN[:, None] @ WR,
             "joints": np.einsum("tij,tbj->tbi", RN, WT), "local": local, "world": world, "pos": pos, "RE": RE}
        self.cache[slot] = c
        return c


def species_model(build, stem):
    d = Path(build) / stem
    meta = json.loads((d / f"{stem}.json").read_text())
    mmd = M.Mmd.parse((d / f"{stem}.MMD").read_bytes())
    return Model(stem, mmd, meta["skeleton"], meta["bone_count"], meta), meta


def retail_model(dw1, disk, types, t):
    stem, nb, skn = types[t]
    mmd = M.Mmd.parse(M.mmd_path(disk, t, stem).read_bytes())
    return Model(f"{stem}({t})", mmd, M.load_skeleton(dw1, skn), nb)


# ------------------------------------------------------------------ measurements

def stream_issues(model, c, last_anim):
    """Problems in the opcode stream itself."""
    out = []
    a, nb, fc = c["dec"], model.nb, c["fc"]
    if fc < 2:
        out.append(f"frame count {fc}")
    tail = a["tail"]
    if len(tail) > 2 and not last_anim and any(tail):
        out.append(f"{len(tail)} bytes after the stream (misparse?)")
    bad = set()
    for op in a["ops"]:
        if op[0] == "key":
            if (op[1] & 0xFFF) > fc:
                out.append(f"key at frame {op[1] & 0xFFF} > frame count {fc}")
            for ins, div, _ in op[2]:
                if (ins & 0x3F) >= nb:
                    bad.add(ins & 0x3F)
                if div == 0:
                    out.append("divisor 0")
    if bad:
        out.append(f"records for bones {sorted(bad)} >= bone count {nb} (writes past the momentum array)")
    return out


def metrics(model, c, home):
    h = model.height
    loc, wor, jt = c["local"], c["world"], c["joints"]
    T = len(loc)
    mb = model.mesh_bones
    m = {"ticks": T, "fc": c["fc"], "forever": c["forever"], "ended": c["ended"], "period": c["period"]}
    disp = np.linalg.norm(jt[:, mb] - jt[:1, mb], axis=2)
    m["motion"] = float(disp.max() / h)
    steps = np.r_[0.0, np.linalg.norm(np.diff(loc, axis=0), axis=2).max(1)] / h if T > 1 else np.zeros(1)
    m["max_step"] = float(steps.max())
    m["active"] = float((steps[1:] > T_ACTIVE).mean()) if T > 1 else 0.0
    P, s0 = c["period"], c["cyc0"]
    if c["forever"] and P and T > s0 + P:
        # what the game shows for as long as the loop runs: one steady cycle
        cyc = jt[s0:s0 + P + 1, mb]
        m["motion_cycle"] = float(np.linalg.norm(cyc - cyc[:1], axis=2).max() / h)
        m["active_cycle"] = float((steps[s0 + 1:s0 + P + 1] > T_ACTIVE).mean())
    else:
        m["motion_cycle"], m["active_cycle"] = m["motion"], m["active"]
    spikes = []
    for t in range(1, T):
        nbh = np.r_[steps[max(1, t - 3):t], steps[t + 1:t + 4]]
        ref = float(np.median(nbh)) if len(nbh) else 0.0
        if steps[t] > T_SPIKE and steps[t] > T_SPIKE_K * max(ref, 0.004):
            spikes.append((t, round(float(steps[t]), 3), round(ref, 3)))
    m["spikes"] = spikes
    if T > 1:
        ang = angle_np(c["R"][1:, mb], c["R"][:-1, mb])
        k = np.unravel_index(int(ang.argmax()), ang.shape)
        m["bone_jump"] = (round(float(ang.max()), 1), int(k[0]) + 1, int(mb[k[1]]))
    else:
        m["bone_jump"] = (0.0, 0, 0)
    if model.head is not None:
        m["head_tilt"] = float(angle_np(c["WR"][:, model.head], c["WR"][:1, model.head]).max())
        hc = model.verts[model.head].mean(0)
        hp = np.einsum("tij,j->ti", c["WR"][:, model.head], hc) + jt[:, model.head]
        if model.torso is not None:
            rt, tt = c["WR"][:, model.torso], jt[:, model.torso]
            hp = np.einsum("tji,tj->ti", rt, hp - tt)
        m["head_travel"] = float(np.linalg.norm(hp - hp[:1], axis=1).max() / h)
    else:
        m["head_tilt"] = m["head_travel"] = None
    # floor (y down: positive y is under the floor)
    low = wor[:, :, 1].max(1)
    m["sink"] = float(max(0.0, low.max()))
    m["sink_tick"] = int(low.argmax())
    m["sink_bone"] = int(model.vbone[int(wor[m["sink_tick"], :, 1].argmax())])
    m["sink_frac"] = float((low > max(8.0, 0.05 * h)).mean())
    m["end_sink"] = float(max(0.0, low[-1]))
    gap = -low
    m["gap_med"] = float(np.median(gap) / h)
    m["airborne"] = float((gap > T_FLOAT_GAP * h).mean())
    # root motion
    pos = c["pos"]
    m["root_end"] = float(np.hypot(pos[-1, 0] - pos[0, 0], pos[-1, 2] - pos[0, 2]))
    m["root_path"] = float(np.hypot(*np.diff(pos[:, [0, 2]], axis=0).T).sum()) if T > 1 else 0.0
    m["root_y"] = (float(-pos[:, 1].max()), float(-pos[:, 1].min()))
    rv = c["vals"][:, 0, 3:6]
    m["root_turn"] = float(np.abs(rv - rv[:1]).max() * 360 / 4096)
    if c["forever"] and P and T > s0 + P + 1:
        seg = pos[s0:s0 + P + 1]
        m["speed"] = float(np.hypot(seg[-1, 0] - seg[0, 0], seg[-1, 2] - seg[0, 2]) / P)
        n = min(P, T - s0 - P)
        d = np.linalg.norm(loc[s0 + P:s0 + P + n] - loc[s0:s0 + n], axis=2).max()
        m["drift"] = float(d)
        # the stream's own net turn per cycle (the game keeps the pose at the loop jump: anim.c tickAnimation moves
        # only the frame and instruction pointer), per bone, wrapped to +-180 degrees
        # per bone, how far its own turn differs between the same phase of two cycles (rotation matrices, so an
        # Euler twin of the same pose counts as no change), at the worst phase
        ang = angle_np(c["R"][s0 + P:s0 + P + n][:, mb], c["R"][s0:s0 + n][:, mb])
        k = np.unravel_index(int(ang.argmax()), ang.shape)
        m["cycle_turn"] = (round(float(ang.max()), 1), int(mb[k[1]]), int(k[0]))
        wrap = [t for t in range(s0 + P, T) if (t - s0) % P in (0, 1)]
        m["seam_step"] = float(max(steps[t] for t in wrap)) if wrap else 0.0
        m["step_med"] = float(np.median(steps[s0 + 1:s0 + P + 1]))
        # stride: how far each foot swings along the floor (model space, forward axis) in a cycle, against how far the
        # root carries the body in that cycle. A planted foot must sweep back as far as the body moves, so a stride
        # well short of the template's share means the feet skate (the body glides over them)
        # feet: the two lowest limb bones (not hung straight on the root: a body lying on the floor is no foot), each
        # followed by its lowest vertex at the cycle's start
        anc = lambda b: {b} | (anc(model.skel[b][1]) if model.skel[b][1] > 0 else set())   # noqa: E731
        lv = {}
        for b in mb:
            if model.skel[b][1] > 0:
                idx = np.where(model.vbone == b)[0]
                lv[b] = int(idx[np.argmax(loc[s0][idx][:, 1])])
        feet = []
        for b in sorted(lv, key=lambda b: -loc[s0][lv[b]][1]):
            if all(b not in anc(f) and f not in anc(b) for f in feet):
                feet.append(b)
            if len(feet) == 2:
                break
        travel = float(np.hypot(*(pos[s0 + P, [0, 2]] - pos[s0, [0, 2]])))
        if len(feet) == 2 and travel > 1:   # a one-mesh baby or an egg has no feet to sweep
            fz = loc[s0:s0 + P + 1][:, [lv[b] for b in feet], 2]
            m["stride"] = float(np.ptp(fz, axis=0).max() / travel)
        else:
            m["stride"] = None
    else:
        m["speed"] = float(m["root_path"] / max(1, T - 1))
        m["drift"] = m["seam_step"] = m["step_med"] = m["cycle_turn"] = m["stride"] = None
    # feet sliding: horizontal world travel of the vertices on the floor at two ticks running
    near = max(3.0, 0.02 * h)
    sl = []
    for t in range(1, T):
        on = (wor[t - 1, :, 1] > -near) & (wor[t, :, 1] > -near)
        if on.sum() >= 3:
            dd = np.hypot(wor[t, on, 0] - wor[t - 1, on, 0], wor[t, on, 2] - wor[t - 1, on, 2])
            sl.append(float(np.median(dd)))
    m["slide_total"] = float(sum(sl))
    m["slide_rate"] = float(np.mean(sl)) if sl else 0.0
    m["contact_ticks"] = len(sl)
    # bone offsets stretching, scales
    L = c["vals"][:, 1:, 6:9]
    ln = np.linalg.norm(L, axis=2)
    m["stretch"] = float((np.abs(ln - ln[:1]).max(0)).max() / h) if T else 0.0
    sc = c["vals"][:, 1:, 0:3] / 4096.0
    m["scale_range"] = (float(sc.min()), float(sc.max()))
    # strike (fastest moment, the tech / training timing)
    prof = np.r_[0.0, np.linalg.norm(np.diff(jt[:, mb], axis=0), axis=2).sum(1)] if T > 1 else np.zeros(1)
    m["profile"] = prof
    # start / end pose vs the home idle
    if home is not None:
        h0 = home["local"][0]
        m["start_gap"] = float(np.linalg.norm(loc[0] - h0, axis=1).max() / h)
        m["end_gap"] = float(np.linalg.norm(loc[-1] - h0, axis=1).max() / h)
    else:
        m["start_gap"] = m["end_gap"] = None
    m["sounds"] = sum(1 for o in c["dec"]["ops"] if o[0] == "sound")
    return m


def strike(prof, upto):
    upto = max(1, min(len(prof), upto))
    return int(np.argmax(prof[:upto])) + 1   # 1-based frame


# ------------------------------------------------------------------ comparison

def judge(slot, meaning, wait, mine, tm, h, ht, ctx):
    """Problems [(severity, code, text)] for one slot; severity 2 = flag, 1 = minor note."""
    p = []
    r = h / ht if ht else 1.0

    def add(sev, code, text):
        p.append((sev, code, text))
    if tm is not None:
        # (a) structure: loop vs end, lengths where the game waits
        if tm["forever"] and not mine["forever"] and wait == "loop":
            add(2, "a", f"template loops for ever, ours ends after {mine['ticks']} ticks")
        if mine["forever"] and not tm["forever"] and wait in ("end", "frame15", "frame6"):
            add(2, "a", "ours loops for ever, the template ends (the game waits for the end)")
        if not mine["forever"] and not tm["forever"] and wait == "end" and tm["fc"] > 4:
            q = mine["fc"] / tm["fc"]
            if q < T_LEN[0] or q > T_LEN[1]:
                add(1, "a", f"length {mine['fc']} vs template {tm['fc']} frames ({q:.2f}x)")
        # (c) frozen / weak / still head
        mc, tc = mine["motion_cycle"], tm["motion_cycle"]
        what = "a loop cycle" if mine["forever"] else "the clip"
        if tc >= 0.04 and (mc < 0.01 or (mc < T_FROZEN and mc / tc < 0.15)):
            add(2, "c", f"frozen: joints travel {mc:.3f} of height over {what} (template {tc:.3f})")
        elif tc >= 0.04 and mc < T_WEAK_ABS and mc / tc < T_WEAK_RATIO:
            add(1, "c", f"weak: joints travel {mc:.3f} of height over {what} = {mc / tc:.2f}x template")
        if tm["active_cycle"] >= 0.5 and tc >= 0.04 and mine["active_cycle"] < 0.15 and mine["ticks"] > 8:
            add(2, "c", f"held: moves on {mine['active_cycle']:.0%} of the ticks of {what} (template {tm['active_cycle']:.0%})")
        if (tm["head_tilt"] or 0) >= T_HEAD_TILT and mine["head_tilt"] is not None and \
                mine["head_tilt"] < T_HEAD_RATIO * tm["head_tilt"] and \
                (mine["head_travel"] or 0) < T_HEAD_RATIO * max(tm["head_travel"] or 0, 1e-6):
            add(1, "c", f"still head: tilt {mine['head_tilt']:.0f} deg vs template {tm['head_tilt']:.0f}, "
                        f"travel {mine['head_travel']:.3f} vs {tm['head_travel']:.3f}")
        # (d) pops
        if len(mine["spikes"]) > len(tm["spikes"]):
            s = max(mine["spikes"], key=lambda x: x[1])
            add(2 if s[1] > 0.25 else 1, "d", f"{len(mine['spikes'])} one-tick pops (template {len(tm['spikes'])}); worst "
                                               f"tick {s[0]}: step {s[1]:.3f} of height vs {s[2]:.3f} around it")
        if mine["bone_jump"][0] > 60 and mine["bone_jump"][0] > 2 * tm["bone_jump"][0]:
            add(1, "d", f"bone {mine['bone_jump'][2]} turns {mine['bone_jump'][0]:.0f} deg in one tick (tick "
                        f"{mine['bone_jump'][1]}; template max {tm['bone_jump'][0]:.0f})")
        if mine["drift"] is not None:
            lim = (tm["drift"] or 0) * r + max(T_DRIFT_ABS, T_DRIFT_REL * h)
            if mine["drift"] > lim:
                add(2 if mine["drift"] > 0.1 * h and slot in LONG_LOOPS else 1, "d",
                    f"loop drifts {mine['drift']:.0f} units a cycle ({mine['drift'] / h:.3f} of height): bone "
                    f"{mine['cycle_turn'][1]} is {mine['cycle_turn'][0]:.0f} deg off its pose one {mine['period']}-tick "
                    f"cycle earlier (template {tm['drift'] or 0:.0f} units, {(tm['cycle_turn'] or (0,))[0]:.0f} deg)")
            if mine["seam_step"] > max(0.05, 3 * max(tm["seam_step"] or 0, mine["step_med"] * 2)):
                add(1, "d", f"seam step {mine['seam_step']:.3f} of height (median step {mine['step_med']:.3f}, template "
                            f"seam {tm['seam_step']:.3f})")
        # (e) floor
        lim = tm["sink"] * r + max(T_SINK_ABS, T_SINK_REL * h)
        if mine["sink"] > lim:
            # deep beyond the template's own and lasting (or held as the end pose) = visible; a toe dipping for a
            # tick or two mid-stride is what the retail walks do too (Agumon's run 34, Gabumon's walk 36)
            deep = mine["sink"] - tm["sink"] * r > 0.10 * h and mine["sink"] > 0.12 * h
            lasting = mine["sink_frac"] >= max(0.2, tm["sink_frac"] + 0.15) or                 (wait == "end" and mine["end_sink"] > tm["end_sink"] * r + 0.08 * h)
            add(2 if deep and lasting else 1, "e",
                f"sinks {mine['sink']:.0f} units under the floor at tick {mine['sink_tick']} (bone {mine['sink_bone']}; "
                f"{mine['sink'] / h:.3f} of height; under on {mine['sink_frac']:.0%} of ticks, end {mine['end_sink']:.0f}; "
                f"template {tm['sink']:.0f} bone {tm['sink_bone']}, {tm['sink_frac']:.0%}, end {tm['end_sink']:.0f})")
        if tm["airborne"] < 0.1 and mine["airborne"] > 0.5 and slot not in (0x2B,):
            hovers = ctx.get("idle_airborne", 0) > 0.5
            add(1 if hovers or mine["gap_med"] <= 0.1 else 2, "e",
                f"floats: off the floor on {mine['airborne']:.0%} of ticks, median gap {mine['gap_med']:.3f} of height "
                f"(template {tm['airborne']:.0%}, {tm['gap_med']:.3f})" + ("; its own idle hovers too" if hovers else ""))
        # (f) root motion
        if slot in LOCO:
            if tm["speed"] > 1:
                q = mine["speed"] / tm["speed"]
                if q < T_SPEED[0] or q > T_SPEED[1]:
                    add(2, "f", f"travels {mine['speed']:.1f} units a tick vs template {tm['speed']:.1f} ({q:.2f}x)")
                if mine.get("stride") is not None and (tm.get("stride") or 0) >= 0.03:
                    q = mine["stride"] / tm["stride"]
                    if q < 0.6:
                        add(2 if q < 0.4 and slot in (0x02, 0x03, 0x04) else 1, "f",
                            f"feet skate: a foot sweeps {mine['stride']:.2f} of the body's travel per cycle vs the "
                            f"template's {tm['stride']:.2f} ({q:.2f}x): the body glides over its feet")
        elif slot != 0x1B:
            lim = max(T_SLIDE_ABS, T_SLIDE_REL * h)
            if abs(mine["root_end"] - tm["root_end"] * (1 if ctx.get("same_root") else 1)) > lim and mine["root_end"] > tm["root_end"] + lim:
                add(2, "f", f"root travels {mine['root_end']:.0f} units (template {tm['root_end']:.0f})")
            if mine["slide_total"] > tm["slide_total"] * r + lim and mine["contact_ticks"] > 4:
                add(1, "f", f"feet on the floor slide {mine['slide_total']:.0f} units over the clip (template "
                            f"{tm['slide_total']:.0f})")
            if abs(mine["root_turn"] - tm["root_turn"]) > 30 and not ctx.get("spin"):
                add(1, "f", f"root turns {mine['root_turn']:.0f} deg (template {tm['root_turn']:.0f})")
        # pose gaps against the home idle (DW1 has no blending: a slot starts and ends on a snap)
        if mine["start_gap"] is not None and tm["start_gap"] is not None and \
                mine["start_gap"] > tm["start_gap"] + T_GAP and slot not in (FIELD_HOME, BATTLE_HOME):
            add(1, "d", f"starts {mine['start_gap']:.2f} of height away from the idle pose (template {tm['start_gap']:.2f})")
        if mine["end_gap"] is not None and tm["end_gap"] is not None and wait == "end" and \
                mine["end_gap"] > tm["end_gap"] + T_GAP:
            add(1, "d", f"ends {mine['end_gap']:.2f} of height away from the idle pose (template {tm['end_gap']:.2f})")
        # (g) values
        if mine["stretch"] > tm["stretch"] * r + T_STRETCH:
            add(1, "g", f"bone offsets change by {mine['stretch']:.2f} of height (template {tm['stretch']:.2f})")
        lo, hi = mine["scale_range"]
        tlo, thi = tm["scale_range"]
        if (lo < 0.5 and lo < tlo - 0.2) or (hi > 2.0 and hi > thi + 0.5):
            add(2, "g", f"bone scales {lo:.2f}..{hi:.2f} (template {tlo:.2f}..{thi:.2f})")
    else:
        if mine["sink"] > max(T_SINK_ABS, 0.05 * h):
            add(2, "e", f"sinks {mine['sink']:.0f} units under the floor at tick {mine['sink_tick']} (no template slot)")
        if mine["spikes"]:
            s = max(mine["spikes"], key=lambda x: x[1])
            add(1, "d", f"{len(mine['spikes'])} one-tick pops; worst tick {s[0]}: step {s[1]:.3f}")
        if mine["drift"] is not None and mine["drift"] > max(T_DRIFT_ABS, T_DRIFT_REL * h):
            add(1, "d", f"loop drifts {mine['drift']:.0f} units a cycle")
    return p


# ------------------------------------------------------------------ species list, techs, training

def training_table(dw1):
    src = (Path(dw1) / "src/trn/trn_reward.c").read_text(encoding="utf-8")
    body = src[src.index("TRN_TRAINING_ANIM_IDS[67][2] = {"):]
    return [(int(x, 0) & 0xFF, int(y, 0) & 0xFF) for x, y in
            re.findall(r"\{\s*(-?0x[0-9a-fA-F]+|-?\d+)\s*,\s*(-?0x[0-9a-fA-F]+|-?\d+)\s*\}", body[:body.index("};")])]


def template_moves(dw1):
    src = (Path(dw1) / "src/main/main.c").read_text(encoding="utf-8")
    body = src[src.index("DigimonPara DIGIMON_DATA["):]
    rows = re.findall(r"DIGIMON_PARA_NAME\(\w+\)\s*(?:0x\w+,\s*){5}\{\s*0x\w+,.*?\{\s*((?:0x[0-9a-f]{2},\s*){16})\}", body, re.S)
    return [[int(x, 16) for x in re.findall(r"0x\w+", r)] for r in rows]


def finisher_index(techs):
    """partner moves[3]: the highest i whose tech is a finisher (0x3A <= tech < 0x71; partner_impl.c / evl.c)."""
    idx = [i for i, t in enumerate(techs) if 0x3A <= t < 0x71]
    return idx[-1] if idx else None


def spec_tech_clips(s):
    out = {}
    for part in (s.get("tech_clips") or "").split(","):
        if "=" in part:
            k, v = part.split("=", 1)
            out[int(k, 16)] = v
    return out


def build_date(build, stem):
    p = Path(build) / stem / f"{stem}.MMD"
    return datetime.fromtimestamp(p.stat().st_mtime).strftime("%m-%d %H:%M")


# ------------------------------------------------------------------ main

def check_species(model, tmodel, meta, s, trn, hits, tmoves):
    """{slot: row} for every slot the template has, plus the species' own tech slots and extra slots."""
    rows = {}
    tpl = s["template"]
    techs = meta.get("techs") or []
    tpos = meta.get("tech_positions") or list(range(len(techs)))
    fin = finisher_index(techs)
    clips_spec = spec_tech_clips(s)
    tt = tmodel.mmd.anim.table
    nt = model.mmd.anim.table
    tslots = [i for i, x in enumerate(tt) if x is not None]
    nslots = [i for i, x in enumerate(nt) if x is not None]
    plan = {}
    for sl in tslots:
        if sl < TECH0:
            plan[sl] = ("same", sl)
    for i, t in enumerate(techs):
        plan[TECH0 + i] = ("tech", TECH0 + tpos[i] if i < len(tpos) else None, i, t)
    tr_slot, tr_frame = trn[tpl] if tpl < len(trn) else (None, None)
    for sl in nslots:
        if sl not in plan:
            plan[sl] = ("extra", None)
    last_idx = len(model.mmd.anim.anims) - 1
    fhome, bhome = model.clip(FIELD_HOME), model.clip(BATTLE_HOME)
    idle_air = metrics(model, fhome, None)["airborne"]
    egg_still = meta.get("egg", {}).get("moving_slots") if isinstance(meta.get("egg"), dict) else None
    tfhome, tbhome = tmodel.clip(FIELD_HOME), tmodel.clip(BATTLE_HOME)
    for sl in sorted(plan):
        kind = plan[sl][0]
        if kind == "tech":
            _, tsl, i, tech = plan[sl]
            meaning = f"tech {i} {tech:#04x}" + (" (finisher)" if i == fin else "")
            who, wait = "battle", "end"
        else:
            meaning, who, wait = SLOT_INFO.get(sl, ("(template tech slot, not one of ours)" if sl >= TECH0 else "?", "other", None))
            tsl = sl if kind == "same" else None
            if sl >= TECH0 and kind == "extra":
                meaning = "extra slot (not in the tech list)"
        row = {"slot": sl, "meaning": meaning, "who": who, "kind": kind, "tslot": tsl, "problems": [], "m": None, "tm": None}
        if sl == tr_slot:
            row["meaning"] += f"; offense training (waits {tr_frame} ticks)"
            row["who"] = "training" if who != "battle" else "battle+training"
        rows[sl] = row
        blob = model.blob(sl)
        if blob is None:
            if kind == "same" or sl == tr_slot or kind == "tech":
                sev = 2 if (wait or sl == tr_slot or kind == "tech") else 1
                row["problems"].append((sev, "a", "missing: the template has this slot (startAnimation returns, the old "
                                                  "animation keeps playing)"))
            row["status"] = "MISSING"
            continue
        try:
            c = model.clip(sl)
        except Exception as e:   # noqa: BLE001
            row["problems"].append((2, "b", f"does not decode / play: {type(e).__name__}: {e}"))
            row["status"] = "ERROR"
            continue
        issues = stream_issues(model, c, nt[sl] == last_idx)
        for t_ in issues:
            row["problems"].append((2, "g", t_))
        home = bhome if sl >= BATTLE_HOME else fhome
        mine = metrics(model, c, home)
        row["m"] = mine
        tm = None
        if tsl is not None and tmodel.blob(tsl) is not None:
            tc = tmodel.clip(tsl)
            tm = metrics(tmodel, tc, tbhome if tsl >= BATTLE_HOME else tfhome)
            row["tm"] = tm
        ctx = {"spin": kind == "tech" and "spin" in clips_spec.get(plan[sl][3], ""), "idle_airborne": idle_air}
        probs = judge(sl, row["meaning"], wait, mine, tm, model.height, tmodel.height, ctx)
        if egg_still is not None and f"{sl:#04x}" not in egg_still:
            # the vision egg (dw1_species_egg.py) holds still in every slot but its moving ones, by design
            probs = [(0 if code in "cf" else sev, code, text) for sev, code, text in probs]
        tmv = sum(1 for o in c["dec"]["ops"] if o[0] == "texmove")
        if tmv:
            probs.append((0, "g", f"{tmv} texture-copy ops in the build folder's MMD (g3_build strips them on the disc)"))
        row["problems"] += probs
        # frame waits
        if sl == 0x08 and mine["fc"] < 15:
            row["problems"].append((1, "a", f"{mine['fc']} frames: the game removes the food on frame 11 and returns the "
                                            f"Tamer to idle on frame 15"))
        if sl == 0x09 and mine["fc"] < 6:
            row["problems"].append((2, "a", f"{mine['fc']} frames: the fade waits for frame count - 5"))
        if sl == tr_slot:
            if mine["fc"] < tr_frame:
                row["problems"].append((2, "a", f"{mine['fc']} frames: offense training fires on tick {tr_frame}"))
            row["train"] = (tr_frame, strike(mine["profile"], len(mine["profile"])),
                            strike(tm["profile"], len(tm["profile"])) if tm else None)
        if kind == "tech":
            tech = plan[sl][3]
            hit = hits.get(tech)
            up = hit if hit else int(0.85 * len(mine["profile"]))
            ms = strike(mine["profile"], up)
            ts = strike(tm["profile"], hit if hit else int(0.85 * len(tm["profile"]))) if tm else None
            row["strike"] = (ms, ts, hit)
            if tm and not tm["forever"] and not mine["forever"]:
                q = mine["fc"] / max(1, tm["fc"])
                if q < 0.75 or q > 1.33:
                    row["problems"].append((1, "a", f"{mine['fc']} frames vs the template's timing source "
                                                    f"{tsl:#04x} {tm['fc']} ({q:.2f}x)"))
            if hit and mine["fc"] < hit and tm and tm["fc"] >= hit:
                row["problems"].append((1, "a", f"ends on frame {mine['fc']}, before the tech's measured hit (frame {hit})"))
            pk = float(mine["profile"].max()) if len(mine["profile"]) else 0.0
            if hit and ts is not None and pk > 0:
                # the strike: fastest moment; compare to the template's against the measured hit
                if ms > hit + 3 and ts <= hit + 1:
                    row["problems"].append((1, "a", f"strike at frame {ms}, after the hit on {hit} (template strikes {ts})"))
        sev = max([x[0] for x in row["problems"]], default=0)
        row["status"] = {0: "ok", 1: "minor", 2: "FLAG"}[sev]
    return rows


def skeleton_issues(model, meta):
    out = []
    n = meta.get("bone_count", model.nb)
    if len(model.skel) != n:
        out.append(f"skeleton has {len(model.skel)} bones, bone_count {n}")
    objs = [o for o, _ in model.skel if o >= 0]
    nobj = len(model.mmd.tmd.objects)
    if len(set(objs)) != len(objs):
        out.append("a mesh object is used by two bones")
    if any(o >= nobj for o in objs):
        out.append(f"bones point past the {nobj} TMD objects")
    if len(objs) != nobj:
        out.append(f"{nobj} TMD objects, {len(objs)} bones with a mesh")
    if any(p < 0 for b, (_, p) in enumerate(model.skel) if b):
        out.append("a bone other than the root has no parent")
    if n > 40:
        out.append(f"{n} bones > the native partner limit 40")
    return out


def calibrate(dw1, disk, types, tlist, out):
    """Every slot of retail types measured against itself with the absolute checks: the distributions the
    thresholds are set from, and the count of retail slots each absolute check would flag."""
    stats = {"sink_rel": [], "spikes": [], "bone_jump": [], "drift": [], "drift_rel": [], "max_step": [], "stretch": [],
             "slide_rel": []}
    lines = []
    for t in tlist:
        m = retail_model(dw1, disk, types, t)
        fh, bh = m.clip(FIELD_HOME), m.clip(BATTLE_HOME)
        for sl, x in enumerate(m.mmd.anim.table):
            if x is None:
                continue
            c = m.clip(sl)
            mt = metrics(m, c, bh if sl >= BATTLE_HOME else fh)
            stats["sink_rel"].append((mt["sink"] / m.height, m.label, sl))
            stats["spikes"].append((len(mt["spikes"]), m.label, sl))
            stats["bone_jump"].append((mt["bone_jump"][0], m.label, sl))
            stats["max_step"].append((mt["max_step"], m.label, sl))
            stats["stretch"].append((mt["stretch"], m.label, sl))
            if mt["drift"] is not None:
                stats["drift"].append((mt["drift"], m.label, sl))
                stats["drift_rel"].append((mt["drift"] / m.height, m.label, sl))
            if sl not in LOCO and sl != 0x1B:
                stats["slide_rel"].append((mt["slide_total"] / m.height, m.label, sl))
    for k, v in stats.items():
        v.sort()
        arr = np.array([x[0] for x in v], float)
        lines.append(f"{k}: n {len(v)}, median {np.median(arr):.3f}, p95 {np.percentile(arr, 95):.3f}, "
                     f"max {arr.max():.3f} ({v[-1][1]} {v[-1][2]:#04x}); top: "
                     + ", ".join(f"{a:.3f} {b} {c:#04x}" for a, b, c in v[-5:]))
    text = "\n".join(lines)
    Path(out).mkdir(parents=True, exist_ok=True)
    (Path(out) / "calibration.txt").write_text(text + "\n", encoding="utf-8")
    print(text)


def main():
    a = sys.argv[1:]
    opt = {}
    sheets = "--sheets" in a
    if sheets:
        a.remove("--sheets")
    for key in ("--only", "--veed", "--calibrate", "--sheet-slots", "--sheet-dir", "--review-dir", "--verdicts"):
        if key in a:
            i = a.index(key)
            opt[key] = a[i + 1]
            del a[i:i + 2]
    dw1, disk, species_json, build, out = a[:5]
    types = M.load_types(dw1)
    if "--calibrate" in opt:
        calibrate(dw1, disk, types, [int(x, 0) for x in opt["--calibrate"].split(",")], out)
        return
    trn = training_table(dw1)
    hits_p = Path(species_json).with_name("tech_hits.json")
    hits = {int(k, 16): v for k, v in json.loads(hits_p.read_text()).items() if not k.startswith("_")} if hits_p.exists() else {}
    tmoves = template_moves(dw1)
    spec = json.loads(Path(species_json).read_text())["species"]
    entries = []
    if "--veed" in opt:   # G1's Veedramon (type 180): Greymon's skeleton, data row and techs (g1_patch_sources.py)
        entries.append((180, {"stem": "VEED", "template": 5}, Path(opt["--veed"])))
    entries += [(181 + i, s, None) for i, s in enumerate(spec)]
    only = set(opt["--only"].split(",")) if "--only" in opt else None
    tcache = {}
    report = []
    for typ, s, path in entries:
        if only and s["stem"] not in only:
            continue
        if path is not None:
            stem, nb, skn = types[s["template"]]
            mmd = M.Mmd.parse(path.read_bytes())
            sk = M.load_skeleton(dw1, skn)
            techs = [x for x in tmoves[s["template"]] if x != 0xFF]
            meta = {"stem": "VEED", "name": "Veedramon", "template": s["template"], "bone_count": nb, "skeleton": sk,
                    "techs": techs, "tech_positions": list(range(len(techs)))}
            model = Model("VEED", mmd, sk, nb, meta)
            date = datetime.fromtimestamp(path.stat().st_mtime).strftime("%m-%d %H:%M")
        else:
            model, meta = species_model(build, s["stem"])
            date = build_date(build, s["stem"])
        t = s["template"]
        if t not in tcache:
            tcache[t] = retail_model(dw1, disk, types, t)
        tmodel = tcache[t]
        print(f"{s['stem']} ({typ}) on {tmodel.label}, built {date}", flush=True)
        rows = check_species(model, tmodel, meta, s, trn, hits, tmoves)
        report.append({"type": typ, "stem": s["stem"], "name": meta.get("name", s["stem"]), "template": tmodel.label,
                       "date": date, "height": model.height, "theight": tmodel.height, "head": model.head,
                       "thead": tmodel.head, "hidden": bool(s.get("hidden")), "skeleton": skeleton_issues(model, meta),
                       "bones": model.nb, "rows": rows})
        if sheets or "--sheet-slots" in opt:
            make_sheets(Path(opt.get("--sheet-dir", Path(out) / "sheets")), s["stem"], model, tmodel, rows, disk, build,
                        s, opt)
        tmodel.cache = {k: v for k, v in tmodel.cache.items() if k in (FIELD_HOME, BATTLE_HOME)}
    verdicts = json.loads(Path(opt["--verdicts"]).read_text(encoding="utf-8")) if "--verdicts" in opt else {}
    write_report(report, Path(out), verdicts, " ".join(["species_anim_check.py"] + sys.argv[1:]))


def fmt_slot(r):
    return f"{r['slot']:#04x}"


# ------------------------------------------------------------------ sheets (ours above, the template below)

def make_sheets(dest, stem, model, tmodel, rows, disk, build, s, opt):
    import tim as TT
    dest.mkdir(parents=True, exist_ok=True)
    want = opt.get("--sheet-slots")
    if want:   # STEM:0xNN,... renders just these (any status)
        pick = {tuple(x.split(":")) for x in want.split(",")}
        flagged = [r for r in rows.values() if (stem, f"{r['slot']:#04x}") in pick and r["m"] is not None]
    else:
        flagged = [r for r in rows.values() if r["status"] == "FLAG" and r["m"] is not None]
    if not flagged:
        return
    if stem == "VEED":
        tim_path = Path(opt["--veed"]).parents[2] / "vpet_veed/VEED/VEED.TIM"
    else:
        tim_path = Path(build) / stem / f"{stem}.TIM"
    sv = sheet_view(model, TT.Tim.parse(tim_path.read_bytes(), 0)[0])
    tsv = sheet_view(tmodel, TT.read_alltim_slot((Path(disk) / "CHDAT/ALLTIM.TIM").read_bytes(), s["template"])[0])
    for r in flagged:
        c = model.clip(r["slot"])
        m = r["m"]
        sinky = any(p[1] == "e" and p[0] == 2 for p in r["problems"])
        interest = [m["sink_tick"]] if sinky else []
        for t, _, _ in sorted(m["spikes"], key=lambda x: -x[1])[:1]:
            interest += [t - 1, t, t + 1]
        if any(p[1] == "d" and "drifts" in p[2] for p in r["problems"]) and c["period"]:
            interest += [c["cyc0"] + k * c["period"] for k in range(3)]
        T = len(c["world"])
        ticks = pick_ticks(T, interest, cols=10)
        out_rows = [(f"{stem} {r['slot']:#04x}", model, sv, c, ticks)]
        if r["tslot"] is not None and tmodel.blob(r["tslot"]) is not None:
            tc = tmodel.clip(r["tslot"])
            Tt = len(tc["world"])
            tt = sorted(set(int(round(t * (Tt - 1) / max(1, T - 1))) for t in ticks))
            out_rows.append((f"{tmodel.label} {r['tslot']:#04x}", tmodel, tsv, tc, tt))
        render_sheet(dest / f"{stem}_{r['slot']:02x}.png", out_rows, size=104)
        print(f"  sheet {stem}_{r['slot']:02x}.png", flush=True)
        if "--review-dir" in opt:   # one strip per slot for looking through many: ours at the key ticks, the template
            rv = Path(opt["--review-dir"])
            rv.mkdir(parents=True, exist_ok=True)
            key = sorted(set(interest) & set(range(T))) or []
            key = sorted(set(key) | set(np.linspace(0, T - 1, max(2, 6 - len(key))).round().astype(int).tolist()))[:7]
            strip = [(f"{stem} {r['slot']:#04x}", model, sv, c, key)]
            if len(out_rows) > 1:
                Tt = len(out_rows[1][3]["world"])
                strip.append((out_rows[1][0], tmodel, tsv, out_rows[1][3],
                              sorted(set(int(round(t * (Tt - 1) / max(1, T - 1))) for t in key))[:4]))
            render_sheet(rv / f"{stem}_{r['slot']:02x}.png", strip, size=92,
                         views=((90, 8),) if sinky else ((35, 30),))

def sheet_view(model, tim):
    """anim_sheet's renderer data (triangles, texture) for a Model and its TIM."""
    import anim_sheet as S
    sv = S.Model.__new__(S.Model)
    idx = np.frombuffer(tim.indices(), np.uint8).reshape(tim.height, tim.width_px)
    sv.tw, sv.th, sv.tris, rows = tim.width_px, tim.height, [], set()
    for oi, o in enumerate(model.mmd.tmd.objects):
        for p in M.decode_prims(o["prims"]):
            row = (p["cba"] - 0x7A00) >> 6
            rows.add(row)
            v, uv = p["verts"], p["uvs"]
            tris = [(0, 1, 2), (1, 3, 2)] if len(v) == 4 else [(0, 1, 2)]
            sv.tris += [(oi, [v[i] for i in k], np.array([uv[i] for i in k], float), row) for k in tris]
    sv.tex = {row: np.array([c[:3] for c in tim.palette(row)], np.uint8)[idx] for row in rows}
    return sv


def per_object(model, verts_t):
    out, k = [np.zeros((0, 3))] * len(model.mmd.tmd.objects), 0
    for b, vs in model.verts.items():
        out[model.skel[b][0]] = verts_t[k:k + len(vs)]
        k += len(vs)
    return out


def render_sheet(path, rows, size=118, cols=12, views=((35, 30), (90, 8))):
    """rows: [(label, model, sheet_view, clip, [ticks])]; one row per clip and view, one camera per row."""
    import anim_sheet as S
    from PIL import Image, ImageDraw
    head = 13
    ncol = max(len(r[4]) for r in rows)
    sheet = Image.new("RGB", (size * ncol, (size + head) * len(rows) * len(views)), (20, 20, 24))
    dr = ImageDraw.Draw(sheet)
    y = 0
    for label, model, sv, clip, ticks in rows:
        # the camera follows the root along the floor (walks and runs stay in frame); heights stay as played
        flat = clip["pos"] * np.array([1.0, 0.0, 1.0])
        meshes = [per_object(model, clip["world"][t] - flat[t]) for t in ticks]
        for vy, vp in views:
            V = S.view(vy, vp)
            cam = S.fit(meshes, V, size)
            for i, (t, wv) in enumerate(zip(ticks, meshes)):
                sheet.paste(S.render(sv, wv, V, cam, size), (i * size, y + head))
                dr.text((i * size + 3, y + 1), (f"{label} " if i == 0 else "") + f"t{t}", fill=(255, 220, 120))
            y += size + head
    sheet = sheet.quantize(colors=96, method=Image.Quantize.MEDIANCUT)
    sheet.save(path, optimize=True)


def pick_ticks(T, interest, cols=12):
    base = list(np.unique(np.linspace(0, T - 1, min(T, cols - len(interest))).round().astype(int)))
    return sorted(set(base) | {t for t in interest if 0 <= t < T})[:cols + 4]


def write_report(report, out, verdicts=None, cmd=""):
    verdicts = verdicts or {}
    out.mkdir(parents=True, exist_ok=True)
    js = []
    for sp in report:
        rows = []
        for sl, r in sorted(sp["rows"].items()):
            def rnd(v):
                if isinstance(v, float):
                    return round(v, 3)
                if isinstance(v, (list, tuple)):
                    return [rnd(x) for x in v]
                return v

            def slim(m):
                if m is None:
                    return None
                return {k: rnd(v) for k, v in m.items() if k != "profile" and not isinstance(v, np.ndarray)}
            rows.append({"slot": sl, "meaning": r["meaning"], "who": r["who"], "status": r["status"], "tslot": r["tslot"],
                         "verdict": verdicts.get(f"{sp['stem']}:{sl:#04x}"),
                         "problems": r["problems"], "strike": r.get("strike"), "train": r.get("train"),
                         "m": slim(r["m"]), "tm": slim(r["tm"])})
        js.append({k: v for k, v in sp.items() if k != "rows"} | {"rows": rows})
    (out / "metrics.json").write_text(json.dumps(js, default=float), encoding="utf-8")
    L = ["# Animation check (measured): every slot of the new species vs its template", "", f"`{cmd}`", "",
         "Made by `work/tools/species_anim_check.py` (DW1 engine port `dw1_anim.play`, every tick, mesh vertices; "
         "template = the retail type's MMD from work/dw1/disks/us). Status per slot: ok / minor / FLAG / MISSING. "
         "Codes: a structure & frame waits, b decode, c frozen / weak / still head, d pops & loop seams, e floor, "
         "f root motion & sliding, g stream / values. Heights are each model's idle height.", ""]
    if verdicts.get("_notes"):
        L += ["## Notes", ""] + list(verdicts["_notes"]) + [""]
    L += ["## Species", "", "| type | stem | name | template | built | bones | height (tmpl) | slots | ok | minor | FLAG | skeleton |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for sp in report:
        st = [r["status"] for r in sp["rows"].values()]
        L.append(f"| {sp['type']} | {sp['stem']} | {sp['name']} | {sp['template']} | {sp['date']} | {sp['bones']} | "
                 f"{sp['height']:.0f} ({sp['theight']:.0f}) | {len(st)} | {st.count('ok')} | {st.count('minor')} | "
                 f"{st.count('FLAG') + st.count('MISSING') + st.count('ERROR')} | {'; '.join(sp['skeleton']) or 'ok'} |")
    L += ["", "## Per-species slot tables", ""]
    for sp in report:
        L += [f"### {sp['stem']} ({sp['name']}, type {sp['type']}, on {sp['template']}, built {sp['date']})", "",
              "| slot | meaning | status | frames (tmpl) | travel (tmpl) | sink (tmpl) | notes |", "|---|---|---|---|---|---|---|"]
        for sl, r in sorted(sp["rows"].items()):
            m, tm = r["m"], r["tm"]
            fr = f"{m['fc']}{'L' if m['forever'] else ''}" if m else "-"
            if tm:
                fr += f" ({tm['fc']}{'L' if tm['forever'] else ''})"
            tv = f"{m['motion']:.2f}" + (f" ({tm['motion']:.2f})" if tm else "") if m else "-"
            sk = f"{m['sink']:.0f}" + (f" ({tm['sink']:.0f})" if tm else "") if m else "-"
            worst = sorted((p for p in r["problems"] if p[0] > 0), key=lambda p: -p[0])
            notes = "; ".join(f"{c}: {t[:70]}" for _, c, t in worst[:2]) + (f" (+{len(worst) - 2})" if len(worst) > 2 else "")
            if r.get("strike"):
                ms, ts, hit = r["strike"]
                notes = (notes + "; " if notes else "") + f"strike f{ms} (tmpl f{ts}, hit f{hit})"
            L.append(f"| {fmt_slot(r)} | {r['meaning']} | {r['status']} | {fr} | {tv} | {sk} | {notes} |")
        L.append("")
    L += ["## Flagged slots (FLAG / MISSING / ERROR)", "",
          "Verdict after looking at the slot's sheet (sheets/<STEM>_<slot>.png, ours above the template): "
          "**real** / **minor** / **false positive**, when a verdicts file was given.", ""]
    for sp in report:
        for sl, r in sorted(sp["rows"].items()):
            if r["status"] in ("FLAG", "MISSING", "ERROR"):
                v = verdicts.get(f"{sp['stem']}:{sl:#04x}")
                L.append(f"- **{sp['stem']} {fmt_slot(r)}** ({r['meaning']}; {r['who']}; built {sp['date']}): "
                         + "; ".join(f"[{c}] {t}" for sev, c, t in r["problems"] if sev == 2)
                         + (f" -> **{v[0]}**: {v[1]}" if v else ""))
    L += ["", "## Minor notes", ""]
    for sp in report:
        for sl, r in sorted(sp["rows"].items()):
            if r["status"] == "minor":
                L.append(f"- {sp['stem']} {fmt_slot(r)} ({r['meaning']}): "
                         + "; ".join(f"[{c}] {t[:150]}" for sev, c, t in r["problems"] if sev > 0))
    (out / "report.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"wrote {out / 'report.md'} and metrics.json")


if __name__ == "__main__":
    main()
