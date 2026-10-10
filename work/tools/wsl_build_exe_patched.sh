#!/bin/bash
# Run inside WSL: build SLUS_010.32 with FILE_OFFSET_TABLE entries repointed and/or sed edits to decomp sources, into work/out/mods/<mod>/; sources are restored afterwards.
#   specs:  NAME=0xSECTOR:0xSIZE        repoint a FILE_OFFSET_TABLE entry (src/main/file_table_us.c)
#           @path/in/decomp.c:SED_EXPR   apply a sed expression to a decomp source file (must change it)
set -euo pipefail

[ $# -ge 2 ] || { echo "usage: wsl_build_exe_patched.sh <mod> SPEC ..."; exit 1; }
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
DW1="$ROOT/work/dw1"
MOD="$1"; shift
TABLE="src/main/file_table_us.c"
OUT="$ROOT/work/out/mods/$MOD"
mkdir -p "$OUT" "$ROOT/work/patches"
cd "$DW1"

git diff --quiet -- src || { echo "decomp sources already modified; refusing"; exit 1; }
trap 'git checkout -- src' EXIT

for spec in "$@"; do
    if [[ "$spec" == @* ]]; then
        file="${spec:1}"; file="${file%%:*}"; expr="${spec#*:}"
        before="$(md5sum "$file")"
        sed -i -E "$expr" "$file"
        [ "$before" != "$(md5sum "$file")" ] || { echo "sed edit did not change $file: $expr"; exit 1; }
    else
        name="${spec%%=*}"; val="${spec#*=}"; sector="${val%%:*}"; size="${val#*:}"
        new="$(printf '0x%08x, 0x%08x' "$sector" "$size")"
        sed -i -E "s|\{ 0x[0-9a-f]{8}, 0x[0-9a-f]{8}, \"${name//./\\.}\" \}|{ $new, \"$name\" }|" "$TABLE"
        grep -q "$new, \"$name\"" "$TABLE" || { echo "entry $name not patched"; exit 1; }
    fi
done
git diff -- src > "$ROOT/work/patches/$MOD.diff"
cat "$ROOT/work/patches/$MOD.diff"

. .venv/bin/activate
make -j"$(nproc)" BUILD_DIR="build/us_$MOD/psx/mwcc" > "$OUT/exe_build.log" 2>&1 || { tail -20 "$OUT/exe_build.log"; exit 1; }
cp "build/us_$MOD/psx/mwcc/SLUS_010.32" "$OUT/SLUS_010.32"

echo "--- exe differences vs retail (1-based offset, old, new in octal):"
cmp -l disks/us/SLUS_010.32 "$OUT/SLUS_010.32" | head -40 || true
for ovl in build/us_$MOD/psx/mwcc/*_REL.BIN; do
    cmp -s "$ovl" "disks/us/$(basename "$ovl")" || echo "overlay differs: $(basename "$ovl")"
done
echo "built $OUT/SLUS_010.32 ($(stat -c %s "$OUT/SLUS_010.32") B; retail $(stat -c %s disks/us/SLUS_010.32) B)"
