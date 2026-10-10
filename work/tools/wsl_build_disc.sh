#!/bin/bash
# Run inside WSL: build a DW1 disc image into work/out/<name>/ from the dumped tree, with optional ISO/PATH=file replacements, then verify it.
set -euo pipefail
export TZ=UTC  # dumpsxiso/mkpsxiso convert ISO dates via local time; DST shifts some by 1 h unless both run in UTC

[ $# -ge 1 ] || { echo "usage: wsl_build_disc.sh <name> [ISO/PATH=replacement ...]"; exit 1; }
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
DW1="$ROOT/work/dw1"
NAME="$1"; shift
OUT="$ROOT/work/out/$NAME"
mkdir -p "$OUT"

python3 "$ROOT/work/tools/dw1_disc.py" xml "$DW1/disks/us/us.xml" "$OUT/$NAME.xml" "$@"
"$DW1/bin/mkpsxiso-2.20-Linux/bin/mkpsxiso" -y -q -o "$OUT/$NAME.bin" -c "$OUT/$NAME.cue" -lba "$OUT/$NAME.lba.txt" "$OUT/$NAME.xml"
python3 "$ROOT/work/tools/dw1_disc.py" verify "$OUT/$NAME.bin" "$DW1"

echo "--- $OUT/$NAME.bin"
sha1sum "$OUT/$NAME.bin" "$ROOT/Digimon World (USA).bin" | sed "s|$ROOT/||"
cmp -s "$OUT/$NAME.bin" "$ROOT/Digimon World (USA).bin" && echo "identical to the original image" \
    || echo "differs from the original image ($(cmp -l "$OUT/$NAME.bin" "$ROOT/Digimon World (USA).bin" 2>/dev/null | wc -l) bytes)"
python3 "$ROOT/work/tools/dw1_disc.py" diff "$ROOT/Digimon World (USA).bin" "$OUT/$NAME.bin"
cat "$OUT/$NAME.cue"
