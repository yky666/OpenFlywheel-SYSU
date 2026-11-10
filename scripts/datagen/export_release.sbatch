#!/bin/bash
#SBATCH -p gpu
#SBATCH -J datagen-export
#SBATCH -c 16
#SBATCH --mem=64G
#SBATCH -t 05:00:00
# CPU-only release export on the Slurm cluster (no --gres, no Isaac): cap_runs.py -> export.py -> audit.py ->
# qc_publish.py, from a repo checkout with XPolicyLab (submit from it; SLURM_SUBMIT_DIR is the working dir):
#   sbatch --export=ALL,N=<name>,UNITS=<units_all.json>,ROOT=<dir of host/batch/>,EPISODES=<n>,OUT=<dir>,ROUND=<id> \
#     -o <OUT>.%j.log scripts/datagen/export_release.sbatch
# Stops before uploading; upload.py, the OBS copy and r2s publish follow by hand (scripts/datagen/SKILL.md).
set -euo pipefail
: "${N:?}" "${UNITS:?}" "${ROOT:?}" "${EPISODES:?}" "${OUT:?}"
PY=${PY:-/shared/home/chongzheng/envs/robodojo-export/bin/python}
cd "${SLURM_SUBMIT_DIR:-$PWD}"
export PYTHONPATH=$PWD:$PWD/XPolicyLab
if [ -e "$OUT" ]; then
  echo "$OUT exists" >&2
  exit 2
fi
rm -rf "data/$N"  # export.py's staging dir in the checkout
step() {
  local s
  s=$(date +%s)
  "$@"
  echo "[$(date +%T)] $(($(date +%s) - s)) s: $1 $2"
}
echo "host $(hostname) cpus $(nproc) revision $(cat CODE_REVISION 2>/dev/null || git rev-parse HEAD)"
step "$PY" scripts/datagen/cap_runs.py --units "$UNITS" --root "$ROOT" --out "$OUT/runs"
runs=()
for r in "$OUT"/runs/*; do runs+=(--run "$r"); done
step "$PY" scripts/datagen/export.py "${runs[@]}" --episodes "$EPISODES" --name "$N" --output "$OUT/lerobot"
step "$PY" scripts/datagen/audit.py --dataset "$OUT/lerobot/$N"
step "$PY" scripts/datagen/qc_publish.py --dataset "$OUT/lerobot/$N" --out "$OUT/qc_eval_result" ${ROUND:+--round "$ROUND"}
du -sh "$OUT/lerobot/$N"
"$PY" -c "import json, sys; print(json.load(open(sys.argv[1]))['status'])" "$OUT/lerobot/$N/final_validation.json"
