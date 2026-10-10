#!/bin/bash
# Run inside WSL: run make in work/dw1 with its .venv active; all arguments are passed to make (e.g. "regenerate", "compare").
set -euo pipefail

DW1="$(cd "$(dirname "$0")/../dw1" && pwd)"
cd "$DW1"
# shellcheck disable=SC1091
. .venv/bin/activate
exec make -j"$(nproc)" "$@"
