#!/usr/bin/env bash
# Restore the RoboDojo eval environment on a DSW instance from the NAS backup (no downloads):
#   conda env  -> /root/miniconda3/envs/RoboDojo (Isaac Sim 5.1, IsaacLab, CuRobo, torch cu128)
#   source     -> /root/RoboDojo (main + pinned submodules; IsaacLab and CuRobo are editable installs from here)
#   assets     -> /data/robodojo-assets from the long-term asset library, Assets linked into /root/RoboDojo
#
#   bash restore_env.sh [BACKUP_DIR]       # default /mnt/workspace/robodojo-env/current
#   SKIP_ASSETS=1 bash restore_env.sh      # code and env only
#
# The paths are fixed because the conda env and the editable installs record them.
set -euo pipefail
BACKUP="${1:-/mnt/workspace/robodojo-env/current}"
CONDA=/root/miniconda3
REPO=/root/RoboDojo

info() { echo -e "\e[1;32m>>> $*\e[0m"; }
die() { echo -e "\e[1;31m[ERROR] $*\e[0m" >&2; exit 1; }

[ -f "$BACKUP/env-RoboDojo.tar.zst" ] || die "no backup at $BACKUP"
[ -e "$REPO" ] && die "$REPO exists; move it away first"
[ -e "$CONDA/envs/RoboDojo" ] && die "$CONDA/envs/RoboDojo exists; move it away first"

missing=()
for pkg in zstd ffmpeg build-essential cmake; do dpkg -s "$pkg" &>/dev/null || missing+=("$pkg"); done
if [ ${#missing[@]} -gt 0 ]; then
  info "apt: ${missing[*]}"
  apt-get update -q && apt-get install -y -q "${missing[@]}"
fi

if [ ! -x "$CONDA/bin/conda" ]; then
  info "miniconda base -> $CONDA"
  mkdir -p "$CONDA"
  tar -I "zstd -T0" -xf "$BACKUP/miniconda3-base.tar.zst" -C "$CONDA"
fi
info "conda env -> $CONDA/envs/RoboDojo"
mkdir -p "$CONDA/envs"
tar -I "zstd -T0" -xf "$BACKUP/env-RoboDojo.tar.zst" -C "$CONDA/envs"
info "source -> $REPO"
mkdir -p "$REPO"
tar -I "zstd -T0" -xf "$BACKUP/src-RoboDojo.tar.zst" -C "$REPO"

if [ "${SKIP_ASSETS:-0}" != 1 ]; then
  info "assets -> /data/robodojo-assets"
  python3 "$REPO/scripts/dsw/restore_assets.py"
fi
ln -sfn /data/robodojo-assets/Assets "$REPO/Assets"

info "check"
export OMNI_KIT_ACCEPT_EULA=YES
# shellcheck disable=SC1091
source "$CONDA/etc/profile.d/conda.sh"
conda activate RoboDojo
cd "$REPO"
python -c "import torch, isaacsim, isaaclab, curobo; print('torch', torch.__version__, 'cuda', torch.cuda.is_available())"
bash scripts/robodojo.sh doctor --skip-policy
info "done: conda activate RoboDojo && cd $REPO (source commit $(cat "$REPO/.source_commit"))"
