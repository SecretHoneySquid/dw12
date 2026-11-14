# G14: the arena's and Battle Mode's fight camera framed for big fighters.
#   python g14_battle_patch_sources.py <dw1 decomp root> <new_techs.json> <species.json> <species build dir>
# The user, 2026-11-04: "the arena is a little bit too zoomed in when there are big megas fighting". std_main.c
# STD_setCameraOrbit and vs_camera.c VS_setCameraOrbit (the same code) keep the camera at least
# STD_DEFAULT_CAM_MIN_DISTANCE (1000) from the fighters' midpoint, 1000 up, aimed 700 below itself: framed for
# fighters up to 500 tall (Megadramon, the tallest retail cup entrant); the Megas are 516-652 (Diaboromon's final
# form 860). dw12ArenaCamOrbit (main, btl.c: STD_REL.BIN has 72 bytes left in its retail sectors) is that code with the
# minimum distance, the height and the aim scaled by the taller fighter's height / 500 (retail framing up to 500).
# The fight also cuts to close-ups at fixed offsets (STD_/VS_selectRandomCamera: a preset 1200-3000 from the attacker;
# STD_/VS_setRandomViewpoint: 512 aside, 512 up, 1200 off the one hit): dw12ArenaCamScale scales those the same way.
# (Terra Force's "cancelled if interrupted" rules, 2026-11-04 / 05, were here as an armour and then
# dw12CancelEarlyTech; since 2026-11-05 its EFE script does it: dw2_fx_efe.py, a held projectile dies with the
# controller, which is all a hit stops: NOTES §30.89.)
# The user, 2026-11-04, on WarGreymon's finisher (MetalGreymon's Giga Destroyer, EFEDAT tech 0x4F): its launchers are
# placed and turned by getSourceBoneTransform(2), MetalGreymon's chest; WarGreymon's bone 2 is his pelvis, turned 138
# degrees from it, so the missiles left his head and one shoulder the wrong way (an anchor bone would renumber his
# bones, voiding his frames files). species.json "bone_fixes" [{"bone", "on", "at", "like"}]: the effect copies
# (BTL_ / STD_ / VS_getSourceBoneTransform) read that bone through dw12SourceBoneMatrix, which gives bone `on`'s
# world matrix composed with a fixed one: turned as the template's `bone` is in slot `like` (relative to its body)
# and placed at `at` (model space) in the species' battle stance (0x21); both computed here from the two models.
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_anim as A  # noqa: E402
import dw1_mmd as M  # noqa: E402
import dw1_src_edit as G  # noqa: E402

a = sys.argv[1:]
if len(a) != 4:
    sys.exit("usage: g14_battle_patch_sources.py <dw1 decomp root> <new_techs.json> <species.json> <species build dir>")
G.root = Path(a[0])
FIRST_NEW = 181   # species.json's first species is type 181 (G1's Veedramon is 180)


def bone_world(mmd, n, skel, slot, bone):
    """(R, t) of `bone` relative to the body's root at the first tick of `slot` (columns normalized)."""
    v = A.play(mmd.anim.anims[mmd.anim.table[slot]], n, ticks=1, keep_root=True)[-1]
    pose = [((0, 0, 0), (0, 0, 0), (4096, 4096, 4096))] + [(tuple(b[3:6]), tuple(b[6:9]), tuple(b[0:3])) for b in v[1:]]
    r, t = M.world_matrices(skel, pose)[bone]
    norms = [sum(r[i][j] ** 2 for i in range(3)) ** 0.5 for j in range(3)]
    return [[r[i][j] / norms[j] for j in range(3)] for i in range(3)], list(t)


def retail_tables(tmp):
    """A folder with the decomp's own src/main/model.c and main.c (git HEAD: the build has grown their tables by now),
    for dw1_mmd.load_types / load_skeleton."""
    for rel in ("src/main/model.c", "src/main/main.c"):
        out = Path(tmp) / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(subprocess.run(["git", "-C", str(G.root), "show", f"HEAD:{rel}"], capture_output=True,
                                       check=True).stdout)
    return Path(tmp)


def bone_fixes(species_json, build):
    """One row per species.json "bone_fixes" entry: type, bone, on, the fixed matrix (rotation x 4096, translation)."""
    with tempfile.TemporaryDirectory() as tmp:
        return bone_fix_rows(species_json, build, retail_tables(tmp))


def bone_fix_rows(species_json, build, tables):
    rows, types, disk = [], M.load_types(tables), G.root / "disks/us"
    for k, sp in enumerate(json.loads(Path(species_json).read_text(encoding="utf-8"))["species"]):
        for f in sp.get("bone_fixes", []):
            stem = sp["stem"]
            meta = json.loads((Path(build) / stem / f"{stem}.json").read_text())
            tstem, tn, tskn = types[meta["template"]]
            rt, _ = bone_world(M.Mmd.parse(M.mmd_path(disk, meta["template"], tstem).read_bytes()), tn,
                               M.load_skeleton(tables, tskn), int(f.get("like", "0x00"), 0), f["bone"])
            c, ct = bone_world(M.Mmd.parse((Path(build) / stem / f"{stem}.MMD").read_bytes()), meta["bone_count"],
                               [tuple(x) for x in meta["skeleton"]], 0x21, f["on"])
            rf = [[sum(c[k2][i] * rt[k2][j] for k2 in range(3)) for j in range(3)] for i in range(3)]   # C^T R_t
            d = [f["at"][i] - ct[i] for i in range(3)]
            tf = [sum(c[k2][i] * d[k2] for k2 in range(3)) for i in range(3)]                           # C^T (at - c)
            rows.append([FIRST_NEW + k, f["bone"], f["on"]] + [round(x * 4096) for r in rf for x in r]
                        + [round(x) for x in tf])
    return rows


fixes = bone_fixes(a[2], a[3])

CODE = f"""
/* dw12 G14 (work/tools/g14_battle_patch_sources.py): the arena's and Battle Mode's fight camera (retail
   STD_setCameraOrbit / VS_setCameraOrbit, here so both call it) with the minimum distance, the height and the aim
   scaled by the taller fighter's height / 500 (retail framing for fighters up to 500 tall) */
void dw12ArenaCamOrbit(Entity *ea, Entity *eb, int32_t minDist, int32_t *near);

void dw12ArenaCamOrbit(Entity *ea, Entity *eb, int32_t minDist, int32_t *near)
{{
	VECTOR *a;
	VECTOR *b;
	VECTOR diff;
	int32_t dist;
	int32_t d;
	int32_t ang;
	int32_t size;

	size = DIGIMON_DATA[ea->type].height;
	if (size < DIGIMON_DATA[eb->type].height) {{
		size = DIGIMON_DATA[eb->type].height;
	}}
	if (size < 500) {{
		size = 500;
	}}
	minDist = minDist * size / 500;
	a = &ea->posData->location;
	b = &eb->posData->location;
	diff.vx = a->vx - b->vx;
	diff.vy = 0;
	diff.vz = a->vz - b->vz;
	dist = SquareRoot0(diff.vx * diff.vx + diff.vz * diff.vz);
	d = (dist * VIEWPORT_DISTANCE) / 200u;
	if (d < minDist) {{
		d = minDist;
	}}
	if (d < minDist + 0x12c) {{
		*near = 1;
	}} else {{
		*near = 0;
	}}
	if (d > 0x1068) {{
		d = 0x1068;
	}}
	ang = 0x1000 - _atan(diff.vx, diff.vz);
	STDVS_CAMERA.translation.vx = b->vx + (int32_t)diff.vx / 2 + (d * diff.vz) / dist;
	STDVS_CAMERA.translation.vy = -0x3e8 * size / 500;
	STDVS_CAMERA.translation.vz = b->vz + diff.vz / 2 - (d * diff.vx) / dist;
	STDVS_CAMERA.rotation.vx = _atan(d, -0x2bc * size / 500) + 0x800;
	STDVS_CAMERA.rotation.vy = ang + 0x800;
	STDVS_CAMERA.rotation.vz = 0;
	STDVS_CAMERA.view.view = GsIDMATRIX;
	STDVS_CAMERA.view.super = &STDVS_CAMERA.coord;
	RotMatrixYXZ(&STDVS_CAMERA.rotation, &STDVS_CAMERA.coord.coord);
	TransMatrix(&STDVS_CAMERA.coord.coord, &STDVS_CAMERA.translation);
	STDVS_CAMERA.coord.flg = 0;
	GsSetView2(&STDVS_CAMERA.view);
}}

/* dw12 G14: the attack close-up (camera presets: 1200-3000 from the attacker) and the hit close-ups (512 aside, 512
   up, 1200 off) scaled like the orbit camera: `v` times the taller fighter's height / 500 */
void dw12ArenaCamScale(Entity *ea, Entity *eb, VECTOR *v);

void dw12ArenaCamScale(Entity *ea, Entity *eb, VECTOR *v)
{{
	int32_t size;

	size = DIGIMON_DATA[ea->type].height;
	if (size < DIGIMON_DATA[eb->type].height) {{
		size = DIGIMON_DATA[eb->type].height;
	}}
	if (size <= 500) {{
		return;
	}}
	v->vx = v->vx * size / 500;
	v->vy = v->vy * size / 500;
	v->vz = v->vz * size / 500;
}}

/* dw12 G14: a tech script's bone read by number (getSourceBoneTransform) for species whose bone of that id is not the
   template's (species.json "bone_fixes"): per row type, bone, the bone it hangs from, then a matrix (rotation x 4096,
   translation) composed onto that bone's world matrix */
int16_t DW12_BONE_FIX[{max(1, len(fixes))}][15] = {{
{(",".join(chr(10) + chr(9) + "{ " + ", ".join(str(v) for v in r) + " }" for r in fixes)) if fixes else chr(9) + "{ -1 }"}
}};
void calculateBoneMatrix(Entity *entity, int32_t boneId, MATRIX *out);
void dw12SourceBoneMatrix(Entity *entity, int32_t bone, MATRIX *out);

void dw12SourceBoneMatrix(Entity *entity, int32_t bone, MATRIX *out)
{{
	MATRIX on;
	MATRIX fix;
	int16_t *row;
	int32_t k;
	int32_t i;

	for (k = 0; k < {len(fixes)}; k++) {{
		row = DW12_BONE_FIX[k];
		if (row[0] == entity->type && row[1] == bone) {{
			calculateBoneMatrix(entity, row[2], &on);
			for (i = 0; i < 9; i++) {{
				fix.m[i / 3][i % 3] = row[3 + i];
			}}
			fix.t[0] = row[12];
			fix.t[1] = row[13];
			fix.t[2] = row[14];
			CompMatrix(&on, &fix, out);
			return;
		}}
	}}
	calculateBoneMatrix(entity, bone, out);
}}

"""

def orbit(fn, a, b, min_dist, near):
    """Retail fn's body -> a call of dw12ArenaCamOrbit."""
    def edit(s):
        i = s.index(f"void {fn}(void)\n{{")
        j = s.index("\n}\n", i) + 3
        body = f"""void {fn}(void)
{{
	dw12ArenaCamOrbit({a}, {b}, {min_dist}, &{near});   /* dw12 G14: framed for big fighters */
}}
"""
        if "GsSetView2(&STDVS_CAMERA.view);" not in s[i:j] or "0x1068" not in s[i:j]:
            sys.exit(f"{fn}: not the retail orbit camera")
        proto = "void dw12ArenaCamOrbit(Entity *ea, Entity *eb, int32_t minDist, int32_t *near);\n\n"
        return s[:i] + proto + body + s[j:]
    return edit


G.edit("src/main/btl.c", lambda s: G.rep(s, "#include <libgs.h>\n", "#include <libgs.h>\n#include <libgte.h>\n")
       .rstrip("\n") + "\n" + CODE)
SCALE_PROTO = "void dw12ArenaCamScale(Entity *ea, Entity *eb, VECTOR *v);\n"


def close_ups(s, prefix, a, b):
    """STD_/VS_selectRandomCamera's preset and STD_/VS_setRandomViewpoint's offset, scaled for big fighters."""
    s = G.rep(s, f"\t{prefix}_setCameraParams(p->unk0, p->unk2, p->unk4, p->unk6, p->unk8, p->unkA);\n",
              f"\t{prefix}_setCameraParams(p->unk0, p->unk2, p->unk4, p->unk6, p->unk8, p->unkA);\n"
              f"\tdw12ArenaCamScale({a}, {b}, &STDVS_CAMERA.translation);   /* dw12 G14 */\n")
    return G.rep(s, f"\t\tv.vz = {prefix}_RANDOM_VIEWPOINTS[idx][2];\n",
                 f"\t\tv.vz = {prefix}_RANDOM_VIEWPOINTS[idx][2];\n\t\tdw12ArenaCamScale({a}, {b}, &v);   /* dw12 G14 */\n")


def std_main(s):
    s = G.rep(s, "int16_t STD_DEFAULT_CAM_MIN_DISTANCE;\n", "int16_t STD_DEFAULT_CAM_MIN_DISTANCE;\n" + SCALE_PROTO)
    s = orbit("STD_setCameraOrbit", "STD_OPPONENT_ENTITY", "&PARTNER_ENTITY.digimonEntity.entity",
              "STD_DEFAULT_CAM_MIN_DISTANCE", "MAIN_D_8013510C")(s)
    return close_ups(s, "STD", "ENTITY_TABLE[1]", "STD_OPPONENT_ENTITY")


G.edit("src/std/std_main.c", std_main)
G.edit("src/vs/vs_camera.c", lambda s: close_ups(
    orbit("VS_setCameraOrbit", "ENTITY_TABLE[2]", "ENTITY_TABLE[1]", "VS_DEFAULT_CAM_MIN_DISTANCE", "MAIN_D_80135284")(
        G.rep(s, "void VS_setCameraOrbit(void);\n", "void VS_setCameraOrbit(void);\n" + SCALE_PROTO)),
    "VS", "ENTITY_TABLE[1]", "ENTITY_TABLE[2]"))
for rel, prefix in (("src/btl/battle_effect.c", "BTL"), ("src/std/std_effect.c", "STD"), ("src/vs/vs_effect.c", "VS")):
    G.edit(rel, lambda s: G.rep(G.rep(
        s, "void calculateBoneMatrix(Entity *entity, int32_t boneId, MATRIX *out);\n",
        "void calculateBoneMatrix(Entity *entity, int32_t boneId, MATRIX *out);\n"
        "void dw12SourceBoneMatrix(Entity *entity, int32_t bone, MATRIX *out);\n"),
        "\tcalculateBoneMatrix(EFE_SCRIPT_CONTEXT->sourceEntity, bone, &m);\n",
        "\tdw12SourceBoneMatrix(EFE_SCRIPT_CONTEXT->sourceEntity, bone, &m);   /* dw12 G14: species bone fixes */\n"))
print(f"G14 battle: arena / Battle Mode camera scaled for fighters over 500 tall; bone fixes: " + (", ".join(f"type {r[0]} bone {r[1]} on {r[2]} {r[3:]}" for r in fixes) or "none"))
