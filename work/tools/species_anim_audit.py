# Audit every built species' care / emote / training animations: plays each slot, measures body motion against the template's same slot, and checks offense training's tech slot reaches the frame training waits for. Prints a Markdown table.
#   python species_anim_audit.py <dw1 decomp root> <disks/us> <species.json> <species build dir> [out.md]
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_anim as A  # noqa: E402
import dw1_mmd as M  # noqa: E402
import dw1_new_species as N  # noqa: E402

SLOTS = [  # (slot, meaning) from partner.c / tamer.c / trn code
    (0x00, "idle"), (0x01, "idle 2"), (0x02, "walk"), (0x03, "slow walk"), (0x04, "run"),
    (0x05, "happy"), (0x07, "sad"), (0x08, "eat"), (0x0D, "refuse food"), (0x0B, "pet / fav. food / doze"),
    (0x0C, "scold"), (0x19, "scold (flagged)"), (0x09, "sleep"), (0x0A, "toilet"),
    (0x0E, "sick / injured"), (0x0F, "hungry"), (0x10, "needs toilet"), (0x11, "sleepy"), (0x12, "tired"),
    (0x13, "unhappy"), (0x15, "slot 0x15"), (0x16, "training 0x16"), (0x17, "slot 0x17"), (0x18, "slot 0x18"),
    (0x1B, "training 0x1B"), (0x1C, "slot 0x1C"),
]


def motion(blob, bones, skel, ticks=90):
    sim = A.play(blob, bones, ticks=ticks, keep_root=False)
    step = max(1, len(sim) // 12)
    ws = [M.world_matrices(skel, [((0, 0, 0), (0, 0, 0), (4096, 4096, 4096))] +
                           [(tuple(v[3:6]), tuple(v[6:9]), tuple(v[0:3])) for v in fr]) for fr in sim[::step]]
    h = max(-p[1] for _, p in ws[0]) or 1
    return max(max(sum((a[1][i] - b[1][i]) ** 2 for i in range(3)) ** 0.5 for a, b in zip(w, ws[0])) for w in ws) / h, len(sim)


def main():
    a = sys.argv[1:]
    dw1, disk, species_json, build = a[:4]
    out_md = a[4] if len(a) > 4 else None
    types = M.load_types(dw1)
    trn_src = (Path(dw1) / "src/trn/trn_reward.c").read_text(encoding="utf-8")
    body = trn_src[trn_src.index("TRN_TRAINING_ANIM_IDS[67][2] = {"):]
    trn = [(int(x, 0) & 0xFF, int(y, 0) & 0xFF) for x, y in
           re.findall(r"\{\s*(-?0x[0-9a-fA-F]+|-?\d+)\s*,\s*(-?0x[0-9a-fA-F]+|-?\d+)\s*\}", body[:body.index("};")])]
    sp = json.loads(Path(species_json).read_text())["species"]
    rows, problems = [], []
    for s in sp:
        meta = json.loads((Path(build) / s["stem"] / f"{s['stem']}.json").read_text())
        n, skel = meta["bone_count"], [tuple(x) for x in meta["skeleton"]]
        mm = M.Mmd.parse((Path(build) / s["stem"] / f"{s['stem']}.MMD").read_bytes())
        tstem, tnb, tskn = types[s["template"]]
        tsk = M.load_skeleton(dw1, tskn)
        tm = M.Mmd.parse(M.mmd_path(disk, s["template"], tstem).read_bytes())
        cells = []
        for slot, _ in SLOTS:
            ti = tm.anim.table[slot] if slot < len(tm.anim.table) else None
            ni = mm.anim.table[slot] if slot < len(mm.anim.table) else None
            if ti is None:
                cells.append("-")
                continue
            if ni is None:
                cells.append("MISSING")
                problems.append(f"{meta['name']} {slot:#04x} missing")
                continue
            mine, _ = motion(mm.anim.anims[ni], n, skel)
            theirs, _ = motion(tm.anim.anims[ti], tnb, tsk)
            r = mine / theirs if theirs > 0.01 else None
            if mine < 0.02:
                tag = "FROZEN"
                problems.append(f"{meta['name']} {slot:#04x} frozen ({mine:.0%} of height)")
            elif r is not None and r < 0.4:
                tag = f"weak {r:.2f}"
                problems.append(f"{meta['name']} {slot:#04x} weak ({r:.2f}x template)")
            elif r is not None and r > 2.5:
                tag = f"strong {r:.2f}"
            else:
                tag = f"ok {r:.2f}" if r is not None else "ok"
            cells.append(tag)
        # offense training: TRN plays TRN_TRAINING_ANIM_IDS[template][0] and waits for frame [1]
        tslot, tframe = trn[s["template"]]
        ni = mm.anim.table[tslot] if tslot < len(mm.anim.table) else None
        fc = (M.decode_anim(mm.anim.anims[ni], n)["head"] & 0x7FFF) if ni is not None else 0
        ok = ni is not None and fc >= tframe
        if not ok:
            problems.append(f"{meta['name']}: offense training slot {tslot:#04x} has {fc} frames, training waits for frame {tframe}")
        rows.append((meta["name"], tstem, cells, f"{tslot:#04x} ({fc} >= {tframe})" if ok else f"PROBLEM {tslot:#04x}"))
    head = "| Digimon | Template | " + " | ".join(f"{m} ({s:#04x})" for s, m in SLOTS) + " | Offense training |"
    lines = [head, "|" + "---|" * (len(SLOTS) + 3)]
    lines += [f"| {nm} | {t} | " + " | ".join(c) + f" | {tr} |" for nm, t, c, tr in rows]
    text = "\n".join(lines) + "\n\n" + ("Problems:\n" + "\n".join(f"- {p}" for p in problems) if problems else "No problems.") + "\n"
    if out_md:
        Path(out_md).write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
