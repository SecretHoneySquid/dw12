# Put chosen animation slots of one build of a species MMD into another build of the same model (same TMD), keeping every other slot's bytes.
#   python species_slot_splice.py <base MMD> <donor MMD> <slot,slot,...> <out MMD>
# For a fix to some slots without rebuilding the rest: a full rebuild re-encodes every slot with the builder as it is
# now (and may pick another precision step for the whole model). The two builds must share the TMD (same skeleton).
# A slot given as SLOT=FILE takes a frames file (dw1_new_species.py --slot-frames format) encoded over the base's own
# animation in that slot, keeping its root motion and sounds: for a slot the donor build lacks (WarGreymon's Buster
# Dive is tech slot 0x32 of the 10-16 build's nine; a build now gives him four). The base's species JSON (next to it)
# gives the skeleton. A slot given as SLOT=SRC (a slot number) plays the base's own animation of slot SRC (one stored
# copy: WarGreymon's finisher 0x36 = his Terra Force 0x34). A frames file spliced into a species whose build JSON has a
# "mouth" record gets the same jaw motion as a rebuild would give it (species_mouth.py).
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_mmd as M  # noqa: E402


def main():
    a = sys.argv[1:]
    if len(a) != 4:
        sys.exit("usage: species_slot_splice.py <base MMD> <donor MMD> <slot[=frames file | =slot],...> <out MMD>")
    base, donor = (M.Mmd.parse(Path(p).read_bytes()) for p in a[:2])
    if base.tmd.build() != donor.tmd.build():
        sys.exit("the two MMDs have different TMDs (not builds of the same model)")
    specs = [x.split("=", 1) for x in a[2].split(",")]
    slots = [int(x[0], 0) for x in specs]
    blobs, table = list(base.anim.anims), list(base.anim.table)
    for s, spec in zip(slots, specs):
        if len(spec) == 2 and spec[1].lower().startswith("0x"):   # the base's own animation of another slot
            src = int(spec[1], 0)
            if s >= len(table) or src >= len(table) or table[src] is None:
                sys.exit(f"slot {s:#04x} / {src:#04x}: not in the base MMD")
            b = base.anim.anims[table[src]]
        elif len(spec) == 2:   # a frames file over the base's own animation in that slot
            if s >= len(table) or table[s] is None:
                sys.exit(f"slot {s:#04x}: not in the base MMD")
            import json
            import dw1_new_species as NS
            meta = json.loads(next(Path(a[0]).parent.glob("*.json")).read_text())
            ta = M.decode_anim(base.anim.anims[table[s]], meta["bone_count"])
            # the build's mouth record (species.json "mouth"): the file's jaw gets the slot's mouth motion, as a rebuild
            b, _ = NS.slot_frames_blob(spec[1], meta["bone_count"], [tuple(x) for x in meta["skeleton"]], ta,
                                       ta["head"] & 0x7FFF, mouth=meta.get("mouth"), slot=s)
        elif s >= len(table) or s >= len(donor.anim.table) or donor.anim.table[s] is None:
            sys.exit(f"slot {s:#04x}: not in both MMDs")
        else:
            b = donor.anim.anims[donor.anim.table[s]]
        if b not in blobs:
            blobs.append(b)
        table[s] = blobs.index(b)
    used = sorted({t for t in table if t is not None})   # drop blobs no slot uses any more
    if table[0] is not None:   # the file's first animation must be slot 0's: AnimBlock.parse (and the game's table
        used.remove(table[0])  # read) take its offset for the table's size
        used.insert(0, table[0])
    new = {o: i for i, o in enumerate(used)}
    data = M.Mmd(base.tmd, M.AnimBlock([None if t is None else new[t] for t in table], [blobs[o] for o in used])).build()
    again = M.Mmd.parse(data)
    assert again.build() == data
    Path(a[3]).write_bytes(data)
    print(f"{a[3]}: slots {', '.join(f'{s:#04x}' for s in slots)} from the donor; {len(used)} animations, {len(data)} B")


if __name__ == "__main__":
    main()
