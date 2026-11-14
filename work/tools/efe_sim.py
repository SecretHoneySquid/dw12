# Run a generated tech EFE block through a Python port of DW1's EFE script VM (fake caster + target) and render every drawTMDYXZ call to a side-view contact sheet PNG; prints spawns, sounds and hits.
#   python efe_sim.py <block.efe> <out.png> [--type N] [--distance D] [--side X] [--radius R] [--height H] [--ticks N] [--every K]
#                     [--move-x VX] [--move-z VZ] [--path K] [--stop-main N]
# (the target stands D ahead and X to the side, DIGIMON_DATA radius R / height H, and moves VX / VZ per tick; a
# projectile hits as findAABBHitEntity tests it: its box against the target's, centred half its height up, half its
# radius wide; --path K prints every K ticks each drawn object's position and its distance to the target's middle;
# --stop-main N stops the start script's spawn at tick N, as a hit on the caster does)
import math
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import efe_disasm as E  # noqa: E402
import tim as T  # noqa: E402

HEAD = 0x100000        # block data (block + 0x34) lives here in the fake address space
CTX = 28
CASTER, TARGET = 1, 2


def rot_y(a):
    t = a * 2 * math.pi / 4096
    return [[math.cos(t), 0, math.sin(t)], [0, 1, 0], [-math.sin(t), 0, math.cos(t)]]


def rot_x(a):
    t = a * 2 * math.pi / 4096
    return [[1, 0, 0], [0, math.cos(t), -math.sin(t)], [0, math.sin(t), math.cos(t)]]


def rot_z(a):
    t = a * 2 * math.pi / 4096
    return [[math.cos(t), -math.sin(t), 0], [math.sin(t), math.cos(t), 0], [0, 0, 1]]


def mul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


def app(m, v):
    return [sum(m[i][k] * v[k] for k in range(3)) for i in range(3)]


class VM:
    def __init__(self, block, src_type, distance, subs):
        self.mem = bytearray(0x200000)
        self.data = bytes(block[0x34:])
        self.mem[HEAD:HEAD + len(self.data)] = self.data
        self.h = E.header(block)
        self.subs = subs
        self.src_type = src_type
        self.caster = {"pos": [0, 0, 0], "ry": 0}                  # faces -z (DW1 forward)
        self.target = {"pos": [0, 0, -distance], "radius": 100, "height": 400, "hit": False, "move": [0, 0, 0]}
        self.target_path = [None]             # target position per tick (index = tick number)
        self.stop_main, self.main_ctx = 0, 0  # --stop-main: the tick a hit on the caster stops the start script's spawn
        self.ctx0 = HEAD + self.h["subEffects"]
        self.tmd = HEAD + self.h["tmdStart"]
        self.cur = self.prev = 0
        self.ctx = self.ctx0
        self.log, self.draws, self.tick_no = [], [], 0
        self.active_section = -1
        self.uv = {}                          # object -> [keyframes [(frames, du, dv)], keyframe, frame in it, (du, dv)]

    # memory helpers
    def r32(self, a):
        return struct.unpack_from("<i", self.mem, a)[0]

    def w32(self, a, v):
        struct.pack_into("<i", self.mem, a, int(v) & 0xFFFFFFFF if v < 0 else int(v)) if False else \
            struct.pack_into("<i", self.mem, a, ((int(v) + 2 ** 31) % 2 ** 32) - 2 ** 31)

    def r16(self, a):
        return struct.unpack_from("<h", self.mem, a)[0]

    def var(self, off, seg):
        return (self.cur if seg == 0 else HEAD) + off

    def cget(self, field):
        return self.r32(self.ctx + 4 * field)

    def cset(self, field, v):
        self.w32(self.ctx + 4 * field, v)

    def push(self, v):
        self.stack.append(v)

    def pop(self):
        return self.stack.pop()

    def run(self, script):
        self.pc, self.stack, self.calls = script, [], [0]
        steps = 0
        while self.pc:
            steps += 1
            if steps > 20000:
                raise SystemExit("script does not terminate")
            w = self.r16(self.pc) & 0xFFFF
            op, a = w & 0xFF, [self.r16(self.pc + 2 * i) for i in range(1, 6)]
            wd = (w >> 8) & 0xF
            if op == 0:
                self.reg, self.pc = a[0], self.pc + 6
            elif op == 1:
                p = self.var(a[0], a[1])
                self.reg = self.r32(p) if wd == 4 else self.r16(p) if wd == 2 else struct.unpack_from("<b", self.mem, p)[0]
                self.pc += 6
            elif op == 3:
                idx = self.r32(self.var(a[2], a[3]))
                self.reg = self.r16(HEAD + a[0] + 2 * idx) if wd == 2 else self.r32(HEAD + a[0] + 4 * idx)
                self.pc += 10
            elif op == 4:
                p = self.var(a[0], a[1])
                x, r = self.r32(p), self.reg
                f = [lambda: r, lambda: x + r, lambda: x - r, lambda: x * r, lambda: int(x / r), lambda: x % r,
                     lambda: x << r, lambda: x >> r][w >> 12]
                self.w32(p, f())
                self.pc += 6
            elif op in (5, 6, 8):
                self.pc = 0
            elif op == 7:
                x, r = self.r32(self.var(a[0], a[1])), self.reg
                ok = [x == r, x != r, x < r, x <= r, x > r, x >= r][w >> 12]
                self.pc = HEAD + a[2] if ok else self.pc + 10
            elif op == 9:
                self.pc = HEAD + a[0]
            elif op == 10:
                self.push(a[0])
                self.pc += 6
            elif op == 11:
                q = self.var(a[0], a[1])
                self.push(self.r32(q) if wd == 4 else self.r16(q))
                self.pc += 6
            elif op == 12:
                self.push(self.var(a[0], a[1]))
                self.pc += 6
            elif op == 13:
                self.calls += [self.ctx, self.pc + 6]
                self.pc = HEAD + a[0]
            elif op == 14:
                self.pc += 2
                getattr(self, self.subs[w >> 8])()
            elif op == 15:
                self.ret()
            elif op == 17:
                self.spawn(a)
            else:
                raise SystemExit(f"opcode {op} not simulated at {self.pc - HEAD:#x}")
        if self.r32(self.r32(self.ctx + 8)) == -1:
            self.cset(0, 0)

    def ret(self):
        self.pc = self.calls.pop()
        if self.pc:
            self.ctx = self.calls.pop()
            self.cur, self.prev = self.cget(2), self.cget(3)

    def spawn(self, a):
        n, inst, stride = a[0], HEAD + a[1], a[3]
        for i in range(n):
            if self.r32(inst) == -1:
                break
            inst += stride
        else:
            self.log.append(f"t{self.tick_no}: spawn FAILED (all {n} instances busy) at {self.pc - HEAD:#x}")
            return self.ret()
        if self.active_section == -1:
            self.active_section = i
        src, tgt = (self.cget(4), self.cget(5)) if self.ctx else (CASTER, TARGET)
        while self.cget(0) != 0:
            self.ctx += CTX
            if self.ctx >= self.tmd:
                self.log.append(f"t{self.tick_no}: spawn FAILED (no free context)")
                return self.ret()
        self.prev, self.cur = self.cur, inst
        self.cset(2, inst)
        self.cset(3, self.prev)
        self.cset(4, CASTER if self.prev == 0 else src)
        self.cset(5, TARGET if self.prev == 0 else tgt)
        self.pc += 12

    # ---- sub-ops (names as in BTL_EFE_SUB_OPCODES)
    def BTL_checkTechCompatibility(self):
        p = self.pop()
        while True:
            t = self.r16(p)
            if t == self.src_type:
                break
            if t < 0:
                self.log.append(f"t{self.tick_no}: type {self.src_type} not in the compatibility list -> effect stops")
                self.pc = 0
                return
            p += 10
        self.cset(6, p + 2)

    def BTL_initializeSubEffectInstructions(self):
        draw, tick = self.pop(), self.pop()
        self.w32(self.cur, 0)
        self.cset(0, tick)
        self.cset(1, draw)

    def BTL_initializeUVAnim(self):
        ptr, _, obj = self.pop(), self.pop(), self.pop()
        n = self.r32(ptr)
        kfs = [struct.unpack_from("<hbb", self.mem, ptr + 4 + 4 * k) for k in range(n)]
        self.uv[obj] = [kfs, 0, 0, (0, 0)]

    def tick_uv(self):
        """BTL_tickEFEUVAnimation: entering a keyframe adds its (du, dv) to the object's UVs."""
        for st in self.uv.values():
            kfs = st[0]
            st[2] += 1
            if st[2] >= kfs[st[1]][0]:
                st[2] = 0
                st[1] = (st[1] + 1) % len(kfs)
                st[3] = ((st[3][0] + kfs[st[1]][1]) % 256, (st[3][1] + kfs[st[1]][2]) % 256)

    def BTL_playEFESound(self):
        s = self.pop()
        if s >= 0:
            self.log.append(f"t{self.tick_no}: sound {s}")

    def BTL_faceTargetEntity(self):
        pass

    def BTL_markEFEFinished(self):
        pass

    def BTL_initializeEFETransform(self):
        if self.prev == 0:
            bo = self.cget(6)
            off = [self.r16(bo + 2 + 2 * k) for k in range(3)]
            p = app(rot_y(self.caster["ry"]), [off[0], off[1] - 250, off[2]])   # bone ~250 units up (no skeleton here)
            vals = [self.caster["pos"][k] + p[k] for k in range(3)] + [0, self.caster["ry"], 0]
        else:
            vals = [self.r32(self.prev + 4 + 4 * k) for k in range(6)]
        for k, v in enumerate(vals):
            self.w32(self.cur + 4 + 4 * k, v)

    def BTL_setTransformToSourceBone(self):
        self.pop()                                   # bone 0 = root at the caster's feet (+25 forward)
        f = app(rot_y(self.caster["ry"]), [0, 0, -25])
        for k, v in enumerate([self.caster["pos"][k] + f[k] for k in range(3)] + [0, self.caster["ry"], 0]):
            self.w32(self.cur + 4 + 4 * k, v)

    def BTL_applyLineAttackHit(self):
        self.pop()
        out = self.pop()
        self.pop()
        self.w32(out, 0)
        pos = [self.r32(self.cur + 4 + 4 * k) for k in range(3)]
        t = self.target
        z0, z1 = sorted((pos[2], self.caster["pos"][2]))          # the line runs from the anchor to the caster's feet
        if not t["hit"] and z0 <= t["pos"][2] + t["radius"] and t["pos"][2] - t["radius"] <= z1:
            t["hit"] = True
            self.w32(out, 1)
            self.log.append(f"t{self.tick_no}: HIT (melee line from {pos})")

    def BTL_copyTargetEntityPosition(self):
        out = self.pop()
        for k in range(3):
            self.w32(out + 4 * k, self.target["pos"][k])

    def BTL_getVectorLength(self):   # getDistance: the vector's length
        v, out = self.pop(), self.pop()
        self.w32(out, math.isqrt(sum(self.r32(v + 4 * k) ** 2 for k in range(3))))

    def BTL_getTargetDigimonSize(self):
        out = self.pop()
        for k, v in enumerate((self.target["radius"], self.target["height"], self.target["radius"])):
            self.w32(out + 4 * k, v)

    def BTL_steerTransformTowardPoint(self):
        turn, speed, tgt = self.pop(), self.pop(), self.pop()
        pos = [self.r32(self.cur + 4 + 4 * k) for k in range(3)]
        ry = self.r32(self.cur + 0x14)
        want = math.atan2(-(self.r32(tgt) - pos[0]), -(self.r32(tgt + 8) - pos[2])) * 2048 / math.pi
        d = (want - ry + 2048) % 4096 - 2048
        ry += max(-turn, min(turn, d))
        self.w32(self.cur + 0x14, ry)
        fwd = app(rot_y(ry), [0, 0, -speed])
        for k in range(3):
            self.w32(self.cur + 4 + 4 * k, pos[k] + fwd[k])

    def BTL_checkCollisionWithDefaultPower(self):
        out, ext = self.pop(), self.pop()
        self.w32(out, 0)
        pos = [self.r32(self.cur + 4 + 4 * k) for k in range(3)]
        e = [self.r32(ext + 4 * k) for k in range(3)]
        t = self.target
        half = t["height"] // 2
        if not t["hit"] and abs(pos[0] - t["pos"][0]) <= e[0] + t["radius"] // 2 \
                and abs(pos[1] - (t["pos"][1] - half)) <= e[1] + half and abs(pos[2] - t["pos"][2]) <= e[2] + t["radius"] // 2:
            t["hit"] = True
            self.w32(out, 1)
            self.log.append(f"t{self.tick_no}: HIT (projectile at {pos})")

    def BTL_addAttackObjectToTarget(self):
        if not self.target["hit"]:
            self.target["hit"] = True
            self.log.append(f"t{self.tick_no}: HIT (attack object on target)")

    def BTL_copyFromParentTransform(self):
        size, off, dst = self.pop(), self.pop(), self.pop()
        for k in range(size // 4):
            self.w32(dst + 4 * k, self.r32(self.prev + off + 4 * k))

    def EFERotateVector(self):
        vp, rp = self.pop(), self.pop()
        r = [self.r32(rp + 4 * k) for k in range(3)]
        v = [self.r32(vp + 4 * k) for k in range(3)]
        out = app(mul(mul(rot_z(r[2]), rot_y(r[1])), rot_x(r[0])), v)
        for k in range(3):
            self.w32(vp + 4 * k, round(out[k]))

    def BTL_drawTMDYXZ(self):
        sp, obj = self.pop(), self.pop()
        self.draws.append((self.tick_no, obj, [self.r32(self.cur + 4 + 4 * k) for k in range(6)],
                           [self.r32(sp + 4 * k) / 4096 for k in range(3)], self.uv.get(obj, [0, 0, 0, (0, 0)])[3]))

    # ---- engine
    def contexts(self):
        c = self.ctx0
        while c + CTX <= self.tmd:
            yield c
            c += CTX

    def frame(self):
        self.tick_no += 1
        if self.tick_no == self.stop_main and self.main_ctx:      # BTL_stopEFESubEffect on the start script's spawn
            self.ctx = self.main_ctx
            self.w32(self.cget(2), -1)
            self.cset(0, 0)
            self.log.append(f"t{self.tick_no}: main script stopped (the caster was hit)")
        for k in (0, 2):
            self.target["pos"][k] += self.target["move"][k]
        self.target_path.append(list(self.target["pos"]))
        for c in self.contexts():
            self.ctx = c
            if self.cget(0):
                self.cur, self.prev = self.cget(2), self.cget(3)
                self.w32(self.cur, self.r32(self.cur) + 1)
                self.run(self.cget(0))
        self.tick_uv()
        for c in self.contexts():
            self.ctx = c
            if self.cget(0):
                self.cur, self.prev = self.cget(2), self.cget(3)
                self.run(self.cget(1))


def decode_tmd(block, h):
    base = 0x34 + h["tmdStart"]
    n = struct.unpack_from("<I", block, base + 8)[0]
    objs = []
    for o in range(n):
        vt, nv, nt, nn, pt, np_, _ = struct.unpack_from("<7I", block, base + 12 + 28 * o)
        verts = [struct.unpack_from("<3h", block, base + 12 + vt + 8 * i) for i in range(nv)]
        p, prims = base + 12 + pt, []
        for _ in range(np_):
            ol, il, fl, md = block[p:p + 4]
            b = block[p + 4:p + 4 + 4 * il]
            nvx = 4 if md & 8 else 3
            uv = [(b[4 * i], b[4 * i + 1]) for i in range(nvx)]
            cba, tsb = struct.unpack_from("<H", b, 2)[0], struct.unpack_from("<H", b, 6)[0]
            vi = struct.unpack_from(f"<{nvx}H", b, 4 * nvx + 4)
            prims.append({"v": vi, "uv": uv, "row": (cba - 0x7A08) >> 6, "semi": bool(md & 2), "abr": (tsb >> 5) & 3})
            p += 4 + 4 * il
        objs.append((verts, prims))
    return objs


def render(block, draws, ticks, out, W=180, H=120, cols=6, zoom=0.11, cx=0.85, cy=0.8, front=False):
    h = E.header(block)
    objs = decode_tmd(block, h)
    tim, _ = T.Tim.parse(block, 0x34 + h["timStart"])
    idx = tim.indices()
    pals = [tim.palette(r) for r in range(tim.clut_rect[3])]
    rows = (len(ticks) + cols - 1) // cols
    img = [[(0, 0, 0)] * (W * cols) for _ in range(H * rows)]
    for n, t in enumerate(ticks):
        ox, oy = (n % cols) * W, (n // cols) * H
        acc = [[[0, 0, 0] for _ in range(W)] for _ in range(H)]
        for x in range(W):                       # ground line + caster/target markers
            acc[int(H * cy)][x] = [40, 40, 40]
        for tk, obj, tr, sc, off in draws:
            if tk != t:
                continue
            verts, prims = objs[obj]
            r = mul(mul(rot_y(tr[4]), rot_x(tr[3])), rot_z(tr[5]))
            pts = []
            for v in verts:
                w = app(r, [v[k] * sc[k] for k in range(3)])
                wx, wy, wz = w[0] + tr[0], w[1] + tr[1], w[2] + tr[2]
                pts.append((W * (0.5 if front else cx) + (wx if front else wz) * zoom, H * cy + wy * zoom))   # side view: -z (toward target) to the left; front view: from the caster
            for p in prims:
                tris = [(0, 1, 2), (1, 3, 2)] if len(p["v"]) == 4 else [(0, 1, 2)]
                for tri in tris:
                    raster(acc, [pts[p["v"][i]] for i in tri],
                           [((p["uv"][i][0] + off[0]) % 256, (p["uv"][i][1] + off[1]) % 256) for i in tri],
                           idx, pals[p["row"]], p["semi"])
        for y in range(H):
            for x in range(W):
                img[oy + y][ox + x] = tuple(min(255, c) for c in acc[y][x])
        for x in range(0, 8):                      # tick number marks
            img[oy + 1][ox + 1 + x] = (90, 90, 90) if x < (t % 8) else img[oy + 1][ox + 1 + x]
    T.write_png(out, W * cols, H * rows, img)


def raster(acc, pts, uvs, idx, pal, semi):
    raster_src(acc, pts, uvs, idx, 256, pal, semi)


def raster_src(acc, pts, uvs, idx, tw, pal, semi):
    """Affine-textured triangle into an additive (semi) or opaque accumulation buffer; texture `tw` texels wide."""
    (x0, y0), (x1, y1), (x2, y2) = pts
    area = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
    if abs(area) < 1e-6:
        return
    H, W = len(acc), len(acc[0])
    for y in range(max(0, int(min(y0, y1, y2))), min(H, int(max(y0, y1, y2)) + 1)):
        for x in range(max(0, int(min(x0, x1, x2))), min(W, int(max(x0, x1, x2)) + 1)):
            px, py = x + 0.5, y + 0.5
            w0 = ((x1 - px) * (y2 - py) - (x2 - px) * (y1 - py)) / area
            w1 = ((x2 - px) * (y0 - py) - (x0 - px) * (y2 - py)) / area
            w2 = 1 - w0 - w1
            if min(w0, w1, w2) < 0:
                continue
            u = int(w0 * uvs[0][0] + w1 * uvs[1][0] + w2 * uvs[2][0])
            v = int(w0 * uvs[0][1] + w1 * uvs[1][1] + w2 * uvs[2][1])
            c = pal[idx[min(len(idx) // tw - 1, max(0, v)) * tw + min(tw - 1, max(0, u))]]
            if c[:3] == (0, 0, 0) and c[3] == 0:
                continue
            if semi:
                acc[y][x] = [a + b for a, b in zip(acc[y][x], c[:3])]
            else:
                acc[y][x] = list(c[:3])


def main():
    a = sys.argv[1:]
    block = Path(a[0]).read_bytes()
    opt = {a[i]: int(a[i + 1]) for i in range(2, len(a) - 1, 2)}
    dw1 = Path(__file__).resolve().parents[1] / "dw1"
    h = E.header(block)
    types = [struct.unpack_from("<h", block, 0)[0]]
    vm = VM(block, 0, opt.get("--distance", 900), E.sub_names(dw1))
    vm.target["pos"][0] = opt.get("--side", 0)
    vm.target["radius"] = opt.get("--radius", vm.target["radius"])
    vm.target["height"] = opt.get("--height", vm.target["height"])
    vm.target["move"] = [opt.get("--move-x", 0), 0, opt.get("--move-z", 0)]
    comp = E.compat_list(block)
    vm.src_type = opt.get("--type", comp[0][0] if comp else 0)
    vm.cur = vm.prev = 0
    vm.ctx = vm.ctx0
    vm.run(HEAD + h["initScript"])                 # loader state 0x16
    vm.cur, vm.ctx, vm.active_section = 0, vm.ctx0, -1
    vm.run(HEAD + h["startScript"])                # BTL_startEFE
    vm.main_ctx = next((c for c in vm.contexts() if vm.r32(c)), 0)
    vm.stop_main = opt.get("--stop-main", 0)
    for _ in range(opt.get("--ticks", 90)):
        vm.frame()
    print("\n".join(vm.log))
    drawn = sorted({d[0] for d in vm.draws})
    print(f"{len(vm.draws)} draws over ticks {drawn[0] if drawn else '-'}..{drawn[-1] if drawn else '-'}")
    if opt.get("--path"):                          # every K ticks: each drawn object's position and its distance to the target's middle
        for t in range(drawn[0] if drawn else 1, (drawn[-1] if drawn else 0) + 1, opt["--path"]):
            tp = vm.target_path[t]
            mid = [tp[0], tp[1] - vm.target["height"] // 2, tp[2]]
            row = [f"obj {o} ({p[0]:6d} {p[1]:6d} {p[2]:6d}) {math.dist(p[:3], mid):6.0f}" for d_t, o, p, _, _ in vm.draws if d_t == t]
            print(f"t{t:3d} target ({tp[0]:6d} {tp[2]:6d})  " + "  ".join(row))
    if drawn:
        every = opt.get("--every", 2)
        ticks = list(range(drawn[0], drawn[-1] + 1, every))
        render(block, vm.draws, ticks, a[1], front=bool(opt.get("--front", 0)), zoom=opt.get("--zoom", 11) / 100)
        print("wrote", a[1], f"({len(ticks)} frames, every {every} ticks)")
    del types


if __name__ == "__main__":
    main()
