#!/bin/bash
# Run inside WSL: extract a DW1 (USA) raw .bin into work/dw1/disks/us with dumpsxiso (as the decomp README does) and record its hashes.
set -euo pipefail
export TZ=UTC  # dumpsxiso/mkpsxiso convert ISO dates via local time; DST shifts some by 1 h unless both run in UTC

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
BIN="${1:-$ROOT/Digimon World (USA).bin}"
DW1="$ROOT/work/dw1"

[ -f "$BIN" ] || { echo "no such image: $BIN"; exit 1; }
echo "image: $BIN"
sha1sum "$BIN"

cd "$DW1"
rm -rf disks/us
mkdir -p disks/us
bin/mkpsxiso-2.20-Linux/bin/dumpsxiso -x disks/us -s disks/us/us.xml "$BIN" > disks/dumpsxiso_us.log 2>&1 \
    || { tail -20 disks/dumpsxiso_us.log; exit 1; }
tail -3 disks/dumpsxiso_us.log

echo "--- extracted: $(find disks/us -type f | wc -l) files, $(du -sh disks/us | cut -f1)"
ls disks/us
sha1sum disks/us/SLUS_010.32
