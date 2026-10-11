# Extract DW1 partner evolution data (names, levels, specialties, tech lists, requirements, paths, stat gains, techs, EFE tech compatibility) from a clean decomp tree + disc to JSON.
#   python dw1_evo_data.py <dw1 decomp root> <disks/us> <out.json>
import json
import re
import struct
import sys
from pathlib import Path

LEVELS = {0: "-", 1: "Fresh", 2: "In-Training", 3: "Rookie", 4: "Champion", 5: "Ultimate"}
# special[] values (DIGIMON_DATA) and the tech id range evolution draws a first tech from (evl.c moveBase)
SPECIALTIES = {0: "Fire", 1: "Battle", 2: "Air", 3: "Earth", 4: "Ice", 5: "Mech", 6: "Filth"}
EFE_BLOCK = 0x5000   # getEFEDATEntry: 10 sectors per tech, indexed by tech id


def body(src, decl):
    m = re.search(decl, src)
    i = src.index("{", m.end() - 1)
    depth = 0
    for j in range(i, len(src)):
        depth += {"{": 1, "}": -1}.get(src[j], 0)
        if depth == 0:
            return src[i + 1:j]
    raise ValueError(decl)


def groups(b):
    out, depth, start = [], 0, None
    for k, c in enumerate(b):
        if c == "{":
            if depth == 0:
                start = k
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                out.append(b[start + 1:k])
    return out


def nums(s):
    return [int(x, 16) for x in re.findall(r"0x[0-9a-fA-F]+", re.sub(r"/\*.*?\*/", "", s, flags=re.S))]


def s16(v):
    return v - 0x10000 if v >= 0x8000 else v


def yaml_names(text, section):
    """en_us strings of a text YAML list section, in order (entries may lack a name: key)."""
    part = text[text.index(f"{section}:\n"):]
    end = re.search(r"\n\S", part)
    part = part[:end.start()] if end else part
    out = []
    for entry in re.split(r"\n    - ", part)[1:]:
        m = re.search(r"en_us: (.*)", entry)
        out.append(m.group(1).strip().strip('"') if m else entry.strip())
    return out


def efe_compat(efe, n_moves, n_types):
    """Per tech: Digimon types listed in its EFE block's EfeTechBoneOffset lists ({type, bone, x, y, z} x n, -1 end;
    BTL_checkTechCompatibility cancels the effect for unlisted types). Heuristic scan; see NOTES."""
    out = []
    for t in range(n_moves):
        blk = efe[t * EFE_BLOCK:(t + 1) * EFE_BLOCK]
        found = set()
        for start in range(0, len(blk) - 20, 2):
            p, ents = start, []
            while p + 10 <= len(blk):
                ty, bone, x, y, z = struct.unpack_from("<5h", blk, p)
                if ty < 0:
                    break
                if not (1 <= ty < n_types and 0 <= bone < 40 and max(abs(x), abs(y), abs(z)) < 2000):
                    ents = None
                    break
                ents.append(ty)
                p += 10
            if ents and len(ents) >= 1 and p + 2 <= len(blk) and struct.unpack_from("<h", blk, p)[0] == -1 \
                    and len(set(ents)) == len(ents):
                found |= set(ents)
        out.append(sorted(found))
    return out


def main():
    a = sys.argv[1:]
    if len(a) != 3:
        sys.exit("usage: dw1_evo_data.py <dw1 decomp root> <disks/us> <out.json>")
    root, disk, out = Path(a[0]), Path(a[1]), Path(a[2])
    main_c = (root / "src/main/main.c").read_text(encoding="utf-8")
    evo_c = (root / "src/main/evolution.c").read_text(encoding="utf-8")
    item_c = (root / "src/main/item.c").read_text(encoding="utf-8")
    names = yaml_names((root / "text/main/main.yaml").read_text(encoding="utf-8"), "DIGIMON_NAMES")
    move_names = yaml_names((root / "text/main/item.yaml").read_text(encoding="utf-8"), "MOVE_NAMES")

    digimon = []
    for g in groups(body(main_c, r"DigimonPara DIGIMON_DATA\[\w+\] = \{")):
        v = nums(g)  # boneCount radius height type level special[3] drop chance moves[16] pad
        digimon.append({"bones": v[0], "level": v[4], "level_name": LEVELS.get(v[4], str(v[4])),
                        "specials": [SPECIALTIES.get(x, None) for x in v[5:8] if x != 0xFF],
                        "moves": [m for m in v[10:26] if m != 0xFF]})
    for i, d in enumerate(digimon):
        d["type"], d["name"] = i, names[i] if i < len(names) else f"type {i}"

    reqs = []
    for g in groups(body(evo_c, r"EvoRequirements EVOLUTION_REQS\[\w+\] = \{")):
        v = nums(g)
        keys = ["digimon", "hp", "mp", "offense", "defense", "speed", "brain", "care", "weight", "discipline",
                "happiness", "battles", "techs"]
        r = {k: s16(x) for k, x in zip(keys, v)}
        r["max_care"], r["max_battles"] = bool(v[13] & 0x10), bool(v[13] & 1)
        reqs.append(r)
    paths = []
    for g in groups(body(evo_c, r"EvolutionPath EVOLUTION_PATHS\[\w+\] = \{")):
        f, t = groups(g)
        paths.append({"from": [x for x in nums(f) if x != 0xFF], "to": [x for x in nums(t) if x != 0xFF]})
    gains = []
    for g in groups(body(evo_c, r"EvoStatsGains EVOLUTION_STATS_GAINS\[\w+\] = \{")):
        v = nums(g)
        gains.append(dict(zip(["hp", "mp", "offense", "defense", "speed", "brain", "target"], v)))

    moves = []
    for k, g in enumerate(groups(body(item_c, r"Move MOVE_DATA\[\w+\] = \{"))):
        v = nums(g)  # distance power mp iframes range special status accuracy statusChance
        moves.append({"id": k, "name": move_names[k] if k < len(move_names) else f"tech {k}", "power": v[1],
                      "mp": v[2], "range": v[4], "specialty": SPECIALTIES.get(v[5]), "status": v[6], "accuracy": v[7]})
    efe = (disk / "ETCHI/EFEDAT.EFE").read_bytes()
    for m, compat in zip(moves, efe_compat(efe, len(moves), len(digimon))):
        m["efe_types"] = compat

    for i, d in enumerate(digimon[:66]):
        d["partner"] = True
        d["requirements"] = reqs[i] if i < len(reqs) else None
        d["path"] = paths[i - 1] if 1 <= i <= len(paths) else None
        d["gains"] = gains[i] if i < len(gains) else None
    out.write_text(json.dumps({"digimon": digimon, "moves": moves}, indent=1), encoding="utf-8")
    print(f"{len(digimon)} Digimon, {len(reqs)} requirement rows, {len(paths)} paths, {len(gains)} stat gains, "
          f"{len(moves)} techs -> {out}")


if __name__ == "__main__":
    main()
