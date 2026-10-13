# Translate retail PS1 library assembly (spimdisasm output in the decomp's asm/) to C on an emulated R3000 register file, for the native build (sound library, see work/native/sdk/psx_cpu.h).
#   python3 mips2c.py <out.c> <ps1 elf> <prefix> <asm file> [<asm file> ...] [--data <data .s> ...] [--extern NAME ...]
# Functions become `void <prefix>_<name>(void)`; data symbols resolve to the build's ELF addresses, code labels and
# function pointers keep their retail addresses (they only identify targets for jr / jalr dispatch).
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import native_layout as L  # noqa: E402

REGS = {n: i for i, n in enumerate(
    "zero at v0 v1 a0 a1 a2 a3 t0 t1 t2 t3 t4 t5 t6 t7 s0 s1 s2 s3 s4 s5 s6 s7 t8 t9 k0 k1 gp sp fp ra".split())}
INSN = re.compile(r"^\s*/\*\s*[0-9A-F]+\s+([0-9A-F]{8})\s+[0-9A-F]{8}\s*\*/(\s+)(\S+)\s*(.*?)\s*(?:/\*.*\*/)?\s*$")
LABEL = re.compile(r"^\s*(?:jlabel\s+|alabel\s+)?(\.L[0-9A-F]+):?\s*$")
GLABEL = re.compile(r"^glabel\s+(\S+)")
BRANCH = {"beq", "bne", "blez", "bgtz", "bltz", "bgez", "beqz", "bnez", "b", "bltzal", "bgezal", "bal"}


class Fn:
    def __init__(self, name):
        self.name, self.insns, self.labels, self.addr = name, [], {}, None


def parse(path):
    """[Fn] with instructions (addr, mnemonic, operands, delay-slot flag) and labels (label -> index)."""
    fns, cur = [], None
    for line in Path(path).read_text(errors="replace").splitlines():
        m = GLABEL.match(line)
        if m:
            cur = Fn(m.group(1))
            fns.append(cur)
            continue
        if line.startswith("endlabel"):
            cur = None
            continue
        if cur is None:
            continue
        m = LABEL.match(line)
        if m:
            cur.labels[m.group(1)] = len(cur.insns)
            continue
        m = INSN.match(line)
        if m:
            addr = int(m.group(1), 16)
            if cur.addr is None:
                cur.addr = addr
            cur.insns.append((addr, m.group(3), m.group(4).strip(), len(m.group(2)) > 2))
    return fns


def reg(s):
    s = s.strip()
    if not s.startswith("$"):
        raise ValueError(f"not a register: {s}")
    return REGS[s[1:]]


class Ctx:
    def __init__(self, syms, funcs, prefix, externs, label_addr):
        self.syms, self.funcs, self.prefix, self.externs, self.label_addr = syms, funcs, prefix, externs, label_addr

    def sym(self, expr):
        """Address of `sym` or `sym + 0x10` (build ELF for data, retail for functions and labels)."""
        m = re.match(r"^\s*([A-Za-z_.$][\w.$]*)\s*(?:([+-])\s*(0x[0-9A-Fa-f]+|\d+))?\s*$", expr)
        if not m:
            raise ValueError(f"symbol expression {expr}")
        name, sign, off = m.groups()
        off = int(off, 0) * (-1 if sign == "-" else 1) if off else 0
        if name in self.label_addr:
            return self.label_addr[name] + off
        if name in self.funcs:
            return self.funcs[name] + off
        if name not in self.syms:
            raise KeyError(f"symbol {name} not in the ELF")
        return self.syms[name] + off

    def imm(self, s):
        s = s.strip()
        m = re.match(r"^%(hi|lo)\((.*)\)$", s)
        if m:
            v = self.sym(m.group(2)) & 0xFFFFFFFF
            if m.group(1) == "hi":
                return ((v + 0x8000) >> 16) & 0xFFFF
            lo = v & 0xFFFF
            return lo - 0x10000 if lo >= 0x8000 else lo
        if not re.match(r"^[-()0-9A-Fa-fx+&>|<\s~]+$", s):
            raise ValueError(f"immediate {s}")
        return eval(s, {"__builtins__": {}})   # noqa: S307 (hex arithmetic from the disassembler only)

    def mem(self, s):
        """offset($reg) -> (base register, offset)."""
        m = re.match(r"^(.*)\((\$\w+)\)$", s.strip())
        if not m:
            raise ValueError(f"memory operand {s}")
        off = self.imm(m.group(1)) if m.group(1).strip() else 0
        return reg(m.group(2)), off


def ops(s):
    out, depth, cur = [], 0, ""
    for ch in s:
        if ch == "," and depth == 0:
            out.append(cur.strip())
            cur = ""
            continue
        depth += ch == "("
        depth -= ch == ")"
        cur += ch
    if cur.strip():
        out.append(cur.strip())
    return out


def R(n):
    return "0u" if n == 0 else f"R[{n}]"


def setr(n, expr):
    return "" if n == 0 else f"R[{n}] = (uint32_t)({expr});"


def u32(v):
    return f"0x{v & 0xFFFFFFFF:08X}u"


def simple(c, fn, mn, a):
    """C for a non-control instruction, or None."""
    o = ops(a)
    if mn == "nop":
        return ""
    if mn in ("addu", "add"):
        return setr(reg(o[0]), f"{R(reg(o[1]))} + {R(reg(o[2]))}")
    if mn in ("subu", "sub"):
        return setr(reg(o[0]), f"{R(reg(o[1]))} - {R(reg(o[2]))}")
    if mn in ("addiu", "addi"):
        return setr(reg(o[0]), f"{R(reg(o[1]))} + {u32(c.imm(o[2]))}")
    if mn == "negu":
        return setr(reg(o[0]), f"0u - {R(reg(o[1]))}")
    if mn in ("and", "or", "xor"):
        op = {"and": "&", "or": "|", "xor": "^"}[mn]
        return setr(reg(o[0]), f"{R(reg(o[1]))} {op} {R(reg(o[2]))}")
    if mn == "nor":
        return setr(reg(o[0]), f"~({R(reg(o[1]))} | {R(reg(o[2]))})")
    if mn in ("andi", "ori", "xori"):
        op = {"andi": "&", "ori": "|", "xori": "^"}[mn]
        return setr(reg(o[0]), f"{R(reg(o[1]))} {op} {u32(c.imm(o[2]) & 0xFFFF)}")
    if mn == "lui":
        return setr(reg(o[0]), u32((c.imm(o[1]) & 0xFFFF) << 16))
    if mn == "slt":
        return setr(reg(o[0]), f"(int32_t){R(reg(o[1]))} < (int32_t){R(reg(o[2]))}")
    if mn == "sltu":
        return setr(reg(o[0]), f"{R(reg(o[1]))} < {R(reg(o[2]))}")
    if mn == "slti":
        return setr(reg(o[0]), f"(int32_t){R(reg(o[1]))} < (int32_t){u32(c.imm(o[2]))}")
    if mn == "sltiu":
        return setr(reg(o[0]), f"{R(reg(o[1]))} < {u32(c.imm(o[2]))}")
    if mn == "sll":
        return setr(reg(o[0]), f"{R(reg(o[1]))} << {c.imm(o[2]) & 31}")
    if mn == "srl":
        return setr(reg(o[0]), f"{R(reg(o[1]))} >> {c.imm(o[2]) & 31}")
    if mn == "sra":
        return setr(reg(o[0]), f"(int32_t){R(reg(o[1]))} >> {c.imm(o[2]) & 31}")
    if mn == "sllv":
        return setr(reg(o[0]), f"{R(reg(o[1]))} << ({R(reg(o[2]))} & 31)")
    if mn == "srlv":
        return setr(reg(o[0]), f"{R(reg(o[1]))} >> ({R(reg(o[2]))} & 31)")
    if mn == "srav":
        return setr(reg(o[0]), f"(int32_t){R(reg(o[1]))} >> ({R(reg(o[2]))} & 31)")
    if mn in ("mult", "multu"):
        t = "int64_t" if mn == "mult" else "uint64_t"
        cast = "(int32_t)" if mn == "mult" else ""
        return (f"{{ {t} p_ = ({t}){cast}{R(reg(o[0]))} * ({t}){cast}{R(reg(o[1]))}; "
                f"LO = (uint32_t)p_; HI = (uint32_t)((uint64_t)p_ >> 32); }}")
    if mn in ("div", "divu"):
        if len(o) == 3:   # div $zero, rs, rt
            o = o[1:]
        return f"psx_{mn}({R(reg(o[0]))}, {R(reg(o[1]))});"
    if mn == "mfhi":
        return setr(reg(o[0]), "HI")
    if mn == "mflo":
        return setr(reg(o[0]), "LO")
    if mn == "mthi":
        return f"HI = {R(reg(o[0]))};"
    if mn == "mtlo":
        return f"LO = {R(reg(o[0]))};"
    loads = {"lw": "MR32({})", "lh": "(uint32_t)(int32_t)(int16_t)MR16({})", "lhu": "MR16({})",
             "lb": "(uint32_t)(int32_t)(int8_t)MR8({})", "lbu": "MR8({})"}
    if mn in loads:
        b, off = c.mem(o[1])
        return setr(reg(o[0]), loads[mn].format(f"{R(b)} + {u32(off)}"))
    stores = {"sw": "MW32", "sh": "MW16", "sb": "MW8"}
    if mn in stores:
        b, off = c.mem(o[1])
        return f"{stores[mn]}({R(b)} + {u32(off)}, {R(reg(o[0]))});"
    if mn in ("lwl", "lwr"):
        b, off = c.mem(o[1])
        return setr(reg(o[0]), f"psx_{mn}({R(reg(o[0]))}, {R(b)} + {u32(off)})")
    if mn in ("swl", "swr"):
        b, off = c.mem(o[1])
        return f"psx_{mn}({R(b)} + {u32(off)}, {R(reg(o[0]))});"
    if mn in ("break", "syscall"):
        return f'psx_trap("{fn.name}", "{mn}");'
    if mn == "mfc0":   # COP0 (status register etc.): plain storage, no effect (sdk/psx_cpu.c)
        return setr(reg(o[0]), f"psx_cop0[{int(o[1].strip().lstrip('$'))} & 31]")
    if mn == "mtc0":
        return f"psx_cop0[{int(o[1].strip().lstrip('$'))} & 31] = {R(reg(o[0]))};"
    if mn in ("cfc2", "ctc2", "mfc2", "mtc2"):
        return f'psx_trap("{fn.name}", "{mn} {a}");'
    return None


def cond(c, mn, a):
    o = ops(a)
    if mn in ("b", "bal"):
        return "1", o[0]
    if mn == "beq":
        return f"{R(reg(o[0]))} == {R(reg(o[1]))}", o[2]
    if mn == "bne":
        return f"{R(reg(o[0]))} != {R(reg(o[1]))}", o[2]
    if mn == "beqz":
        return f"{R(reg(o[0]))} == 0", o[1]
    if mn == "bnez":
        return f"{R(reg(o[0]))} != 0", o[1]
    rel = {"blez": "<= 0", "bgtz": "> 0", "bltz": "< 0", "bgez": ">= 0", "bltzal": "< 0", "bgezal": ">= 0"}[mn]
    return f"(int32_t){R(reg(o[0]))} {rel}", o[1]


def call_expr(c, target):
    if target in c.funcs_local:
        return f"{c.prefix}_{target}();"
    if target in c.externs:
        return f"psx_ext_{target}();"
    return f'psx_call({u32(c.sym(target))});'


def translate_fn(c, fn, out):
    out.append(f"void {c.prefix}_{fn.name}(void)")
    out.append("{")
    label_at = {}
    for name, idx in fn.labels.items():
        label_at.setdefault(idx, []).append(name)
    i, n = 0, len(fn.insns)
    while i < n:
        for name in label_at.get(i, []):
            out.append(f"{name[1:]}:;")
        addr, mn, a, _ = fn.insns[i]
        delay = ""
        if mn in BRANCH or mn in ("j", "jal", "jr", "jalr"):
            if i + 1 < n:
                d_addr, d_mn, d_a, _ = fn.insns[i + 1]
                if (i + 1) in label_at:
                    raise ValueError(f"{fn.name}: label on a delay slot at 0x{d_addr:08X}")
                ds = simple(c, fn, d_mn, d_a)
                if ds is None:
                    raise ValueError(f"{fn.name}: delay slot {d_mn} {d_a}")
                delay = ds
            i += 2
            if mn in BRANCH:
                cexpr, target = cond(c, mn, a)
                link = mn in ("bltzal", "bgezal", "bal")
                if target not in fn.labels:
                    raise ValueError(f"{fn.name}: branch to {target} outside the function")
                if link:
                    raise ValueError(f"{fn.name}: {mn} not supported")
                out.append(f"    {{ int c_ = {cexpr}; {delay} if (c_) goto {target[1:]}; }}")
            elif mn == "j":
                target = ops(a)[0]
                if target in fn.labels:
                    out.append(f"    {delay} goto {target[1:]};")
                else:
                    out.append(f"    {delay} {call_expr(c, target)} return;")
            elif mn == "jal":
                out.append(f"    {delay} R[31] = {u32(addr + 8)}; {call_expr(c, ops(a)[0])}")
            elif mn == "jr":
                r = reg(ops(a)[0])
                if r == 31:
                    out.append(f"    {delay} return;")
                else:
                    cases = " ".join(f"case {u32(c.label_addr[lb])}: goto {lb[1:]};" for lb in fn.labels)
                    out.append(f"    {{ uint32_t t_ = {R(r)}; {delay} switch (t_) {{ {cases} "
                               f"default: psx_bad_jump(\"{fn.name}\", t_); return; }} }}")
            else:   # jalr
                o = ops(a)
                r = reg(o[-1])
                out.append(f"    {{ uint32_t t_ = {R(r)}; {delay} R[31] = {u32(addr + 8)}; psx_call(t_); }}")
            continue
        s = simple(c, fn, mn, a)
        if s is None:
            raise ValueError(f"{fn.name}: unsupported {mn} {a} at 0x{addr:08X}")
        if s:
            out.append(f"    {s}")
        i += 1
    for name in label_at.get(n, []):
        out.append(f"{name[1:]}:;")
    out.append("}")
    out.append("")


DATA = re.compile(r"^\s*(?:/\*.*?\*/)?\s*\.(word|short|half|byte|asciz|ascii|space)\s+(.*?)\s*$")


def parse_data(path, c):
    """[(label, [bytes])] of a spimdisasm data .s; .word symbol references resolved."""
    out, cur = [], None
    for line in Path(path).read_text(errors="replace").splitlines():
        s = line.strip()
        m = re.match(r"^dlabel(?:_section)?\s+(\S+)$", s)
        if m:
            cur = (m.group(1), bytearray())
            out.append(cur)
            continue
        if cur is None:
            continue
        m = DATA.match(line)
        if not m:
            continue
        kind, val = m.groups()
        if kind not in ("asciz", "ascii"):
            val = re.sub(r"/\*.*?\*/", "", val).strip()   # a trailing /* invalid instruction */
        if kind in ("asciz", "ascii"):
            txt = bytes(val.strip()[1:-1], "latin-1").decode("unicode_escape").encode("latin-1")
            cur[1].extend(txt + (b"\0" if kind == "asciz" else b""))
        elif kind == "space":
            cur[1].extend(bytes(int(val, 0)))
        else:
            size = {"word": 4, "short": 2, "half": 2, "byte": 1}[kind]
            for v in ops(val):
                try:
                    x = c.imm(v)
                except (ValueError, NameError, SyntaxError):
                    x = c.sym(v)
                cur[1].extend((x & ((1 << (8 * size)) - 1)).to_bytes(size, "little"))
    return out


def main():
    a = sys.argv[1:]
    out_path, elf, prefix = a[0], a[1], a[2]
    rest = a[3:]
    asm = [x for i, x in enumerate(rest) if not x.startswith("--") and (i == 0 or rest[i - 1] not in ("--data", "--extern"))]
    data = [rest[i + 1] for i, x in enumerate(rest) if x == "--data"]
    externs = {rest[i + 1] for i, x in enumerate(rest) if x == "--extern"}
    objects, sections, plain = L.read_elf(elf)
    syms = {k: v[0] for k, v in objects.items()}
    syms.update(plain)
    fns = [f for p in asm for f in parse(p)]
    funcs = {f.name: f.addr for f in fns}
    label_addr = {}
    for f in fns:
        for lb, idx in f.labels.items():
            label_addr[lb] = f.insns[idx][0] if idx < len(f.insns) else f.insns[-1][0] + 4
    c = Ctx(syms, funcs, prefix, externs, label_addr)
    c.funcs_local = set(funcs)
    body = [f"/* Generated by mips2c.py from {', '.join(Path(p).name for p in asm)} (retail code of DW1, built locally;",
            " * never committed). See work/native/sdk/psx_cpu.h for the CPU and memory model. */",
            '#include "psx_cpu.h"', ""]
    body += [f"void {prefix}_{f.name}(void);" for f in fns]
    body += [f"void psx_ext_{e}(void);" for e in sorted(externs)]
    body.append("")
    errors = 0
    for f in fns:
        try:
            translate_fn(c, f, body)
        except (ValueError, KeyError) as e:
            errors += 1
            print(f"mips2c: {e}", file=sys.stderr)
            body.append(f"void {prefix}_{f.name}(void) {{ psx_trap(\"{f.name}\", \"not translated\"); }}")
            body.append("")
    # function table for psx_call (retail address -> function)
    body.append(f"const PsxFn {prefix}_functions[] = {{")
    body += [f"    {{ {u32(f.addr)}, {prefix}_{f.name}, \"{f.name}\" }}," for f in fns]
    body += ["    { 0, 0, 0 },", "};", ""]
    # data images (build addresses)
    blocks = []
    for p in data:
        for label, b in parse_data(p, c):
            if label not in syms:
                print(f"mips2c: data {label} not in the ELF", file=sys.stderr)
                errors += 1
                continue
            blocks.append((syms[label], bytes(b)))
    for k, (addr, b) in enumerate(blocks):
        body.append(f"static const unsigned char data_{k}[{max(len(b), 1)}] = {{ {', '.join(str(x) for x in b) or '0'} }};")
    body.append(f"const PsxData {prefix}_data[] = {{")
    body += [f"    {{ {u32(addr)}, data_{k}, {len(b)} }}," for k, (addr, b) in enumerate(blocks)]
    body += ["    { 0, 0, 0 },", "};", ""]
    Path(out_path).write_text("\n".join(body) + "\n")
    print(f"mips2c: {len(fns)} functions, {sum(len(f.insns) for f in fns)} instructions, {len(blocks)} data blocks, "
          f"{errors} problems -> {out_path}")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
