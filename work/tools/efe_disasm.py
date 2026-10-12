# Disassemble one DW1 tech's EFE script block (EFEDAT.EFE, 0x5000 bytes per tech id) using the VM layout of btl/battle_effect.c.
#   python efe_disasm.py <EFEDAT.EFE> <tech id> [dw1 decomp root]
import re
import struct
import sys
from pathlib import Path

BLOCK = 0x5000
HEADER = ["startScript", "initScript", "uvAnims", "uvAnimsEnd", "subEffects", "tmdStart", "tmdEnd",
          "timStart", "timEnd", "dataEnd", "unk28", "numSubEffects", "effectId"]
# main opcodes (BTL_jtbl_80073604): name, size in bytes
OPS = {0: ("ld.imm", 6), 1: ("ld.var", 6), 2: ("ld.rand", 2), 3: ("ld.idx", 10), 4: ("op", 6), 5: ("stop", 2),
       6: ("stop", 2), 7: ("br", 10), 8: ("stop", 2), 9: ("jmp", 4), 10: ("push.imm", 6), 11: ("push.var", 6),
       12: ("push.addr", 6), 13: ("call", 6), 14: ("sub", 2), 15: ("ret", 2), 16: ("pop.var", 6), 17: ("spawn", 12)}
WIDTH = {4: "s32", 2: "s16"}
OPERATORS = ["set", "add", "sub", "mul", "div", "mod", "shl", "shr"]
COMPARE = ["eq", "ne", "lt", "le", "gt", "ge"]


def sub_names(dw1):
    src = (Path(dw1) / "src/btl/battle_effect.c").read_text(encoding="utf-8", errors="replace")
    body = src[src.index("BTL_EFE_SUB_OPCODES[97] = {"):]
    return {int(n): f for n, f in re.findall(r"\{\s*(\d+),\s*(\w+)\s*\}", body[:body.index("};")])}


def header(blk):
    return dict(zip(HEADER, struct.unpack_from("<13i", blk, 0)))


def var(seg, off, width=""):
    return f"{'g' if seg else 'l'}{width}[{off:#x}]"


def disasm(blk, subs):
    h = header(blk)
    data = blk[0x34:]
    s16 = lambda o: struct.unpack_from("<h", data, o)[0]  # noqa: E731
    todo = [(h["startScript"], "start"), (h["initScript"], "init")]
    labels, seen, lines = {h["startScript"]: "start", h["initScript"]: "init"}, set(), {}
    pending_addr = []
    while todo:
        pc, _ = todo.pop()
        while pc not in seen and 0 <= pc < len(data) - 2:
            seen.add(pc)
            w = s16(pc) & 0xFFFF
            op = w & 0xFF
            if op not in OPS:
                lines[pc] = f"??? {w:#06x}"
                break
            name, size = OPS[op]
            a = [s16(pc + 2 * i) for i in range(1, size // 2)]
            wd = WIDTH.get((w >> 8) & 0xF, "s8")
            if op == 0:
                txt = f"ld.imm {a[0]}"
            elif op == 1:
                txt = f"ld {var(a[1], a[0], wd)}"
            elif op == 3:
                iw = WIDTH.get((w >> 12) & 0xF, "s8")
                txt = f"ld g{wd}[{a[0]:#x} + {var(a[3], a[2], iw)}]"
            elif op == 4:
                txt = f"{OPERATORS[(w >> 12) & 7]} {var(a[1], a[0], wd)}, reg"
            elif op == 7:
                txt = f"br.{COMPARE[(w >> 12) % 6]} {var(a[1], a[0], wd)}, reg -> L{a[2]:04x}"
                labels.setdefault(a[2], f"L{a[2]:04x}")
                todo.append((a[2], "br"))
            elif op == 9:
                txt = f"jmp L{a[0]:04x}"
                labels.setdefault(a[0], f"L{a[0]:04x}")
                todo.append((a[0], "jmp"))
            elif op == 10:
                txt = f"push {a[0]}"
            elif op == 11:
                txt = f"push {var(a[1], a[0], wd)}"
            elif op == 12:
                txt = f"push &{var(a[1], a[0])}"
                if a[1]:
                    pending_addr.append(a[0])
            elif op == 13:
                txt = f"call F{a[0]:04x}"
                labels.setdefault(a[0], f"F{a[0]:04x}")
                todo.append((a[0], "call"))
            elif op == 14:
                txt = f"sub {subs.get(w >> 8, w >> 8)}"
                if (w >> 8) == 2 and len(pending_addr) >= 2:   # initializeSubEffectInstructions(tick, render)
                    for t, kind in ((pending_addr[-2], "tick"), (pending_addr[-1], "draw")):
                        labels.setdefault(t, f"{kind}_{t:04x}")
                        todo.append((t, kind))
                pending_addr = []
            elif op == 16:
                txt = f"pop -> {var(a[1], a[0])}"
            elif op == 17:
                txt = f"spawn n={a[0]} inst=g[{a[1]:#x}] stride={a[3]:#x} ({a[2]}, {a[4]})"
            else:
                txt = name
            lines[pc] = txt
            pc += size
            if op in (5, 6, 8, 9, 15):
                break
    out = []
    for pc in sorted(lines):
        if pc in labels:
            out.append(f"{labels[pc]}:")
        out.append(f"  {pc:04x}  {lines[pc]}")
    return h, out


def compat_list(blk):
    """The start script's BTL_checkTechCompatibility list: [(type, bone, x, y, z)] (EfeTechBoneOffset, 10 bytes)."""
    h = header(blk)
    data = blk[0x34:]
    pc = h["startScript"]
    if not 0 <= pc < len(data) - 2:          # unused block (tech 121 has a garbage header)
        return []
    for _ in range(40):
        w = struct.unpack_from("<H", data, pc)[0]
        op = w & 0xFF
        if op == 12 and struct.unpack_from("<H", data, pc + 6)[0] == 0x0E:     # push &g[x]; sub 0
            p, out = struct.unpack_from("<h", data, pc + 2)[0], []
            while True:
                e = struct.unpack_from("<5h", data, p)
                if e[0] < 0:
                    return out
                out.append(e)
                p += 10
        if op not in OPS:
            break
        pc += OPS[op][1]
    return []


def main():
    efe, tid = sys.argv[1], int(sys.argv[2], 0)
    dw1 = sys.argv[3] if len(sys.argv) > 3 else str(Path(__file__).resolve().parents[1] / "dw1")
    blk = Path(efe).read_bytes()[tid * BLOCK:(tid + 1) * BLOCK]
    h, out = disasm(blk, sub_names(dw1))
    print(" ".join(f"{k}={v:#x}" for k, v in h.items()))
    print("\n".join(out))


if __name__ == "__main__":
    main()
