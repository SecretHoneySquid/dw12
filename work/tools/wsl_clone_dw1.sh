#!/bin/bash
# Run inside WSL: clone an LF-line-ending build copy of games/dw1 into work/dw1, init submodules, install cc_mips.dll.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
SRC="$ROOT/games/dw1"
DST="$ROOT/work/dw1"
DLL="$ROOT/work/vendor/codewarrior_r4/extracted/CodeWarrior PSX Pro/bin/plugins/Compiler/cc_mips.dll"

if [ ! -d "$DST/.git" ]; then
    git -c core.autocrlf=false clone "$SRC" "$DST"
    git -C "$DST" remote set-url origin https://github.com/jype0/dw_decomp.git
fi
git -C "$DST" -c core.autocrlf=false submodule update --init --recursive

mkdir -p "$DST/bin/cc_mips"
cp "$DLL" "$DST/bin/cc_mips/cc_mips_40.dll"

echo "dw1 commit: $(git -C "$DST" rev-parse --short HEAD)"
git -C "$DST" submodule status
grep -c $'\r' "$DST/tools/dl_deps.sh" >/dev/null && echo "WARNING: CRLF in dl_deps.sh" || echo "line endings: LF"
sha256sum "$DST/bin/cc_mips/cc_mips_40.dll"
