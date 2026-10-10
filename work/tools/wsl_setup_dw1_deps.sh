#!/bin/bash
# Run inside WSL: create work/dw1/.venv, pip-install the decomp's requirements, and fetch its hash-checked tools into work/dw1/bin.
set -euo pipefail

DW1="$(cd "$(dirname "$0")/../dw1" && pwd)"
cd "$DW1"

# Recreate the venv if it is missing or was made by another distro's Python (e.g. 22.04 vs 24.04).
want="$(python3 --version 2>&1)"
have="$(.venv/bin/python --version 2>&1 || true)"
if [ "$have" != "$want" ]; then
    echo "venv: '$have' != '$want', recreating"
    rm -rf .venv
    python3 -m venv --copies .venv
fi
.venv/bin/python -m pip install --quiet --upgrade pip
.venv/bin/python -m pip install --quiet -r requirements.txt
.venv/bin/python -m pip list 2>/dev/null | grep -iE "splat64|spimdisasm|rabbitizer|pyyaml|crunch64" || true

# dl_deps.sh checks each download against bin/*.sha256 with relative paths, so it must run from the repo root.
bash tools/dl_deps.sh > dl_deps.log 2>&1 || { tail -20 dl_deps.log; exit 1; }
grep -E ": OK$|FAILED" dl_deps.log
ls bin
