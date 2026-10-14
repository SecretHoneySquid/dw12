#!/bin/bash
# Runs work/tools/hd_upscale.py in the WSL venv with PyTorch (~/venvs/dw12-upscale): paths are the Windows repo's, as /mnt/c/... .
#   wsl -d Ubuntu-24.04 -- bash /mnt/c/.../work/tools/wsl_upscale.sh <hd_upscale.py arguments>
set -e
TOOLS="$(cd "$(dirname "$0")" && pwd)"
cd /tmp
exec "$HOME/venvs/dw12-upscale/bin/python" -I "$TOOLS/hd_upscale.py" "$@"
