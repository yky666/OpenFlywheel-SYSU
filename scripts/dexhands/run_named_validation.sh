#!/usr/bin/env bash
# Keep this command in a live SSH session: the member SSH sandbox cleans up detached children.
set -euo pipefail
cd "$(dirname "$0")/../.."
run_root=$(realpath -m "${1:?usage: run_named_validation.sh OUTPUT_DIR [GPU]}")
gpu="${2:-0}"
[ ! -e "$run_root" ] || { echo "Refusing existing output: $run_root" >&2; exit 1; }
mkdir -p "$run_root"
export OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 MKL_NUM_THREADS=2
export PYTHONPATH=.:XPolicyLab:third_party/IsaacLab/source/isaaclab
export LD_LIBRARY_PATH=/workspace/_libs${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}
while true; do
  free=$(nvidia-smi --id="$gpu" --query-gpu=memory.free --format=csv,noheader,nounits)
  if (( free >= 10000 )); then break; fi
  echo "$(date -Iseconds) waiting: GPU $gpu has ${free} MiB free; need 10000 MiB"
  sleep 30
done
export CUDA_VISIBLE_DEVICES="$gpu"
export ROBODOJO_FORCE_PHYSX_MONITOR=1 ROBODOJO_FATAL_FORCE_EXIT_GRACE_S=5 ROBODOJO_FATAL_RESTART_COUNT=3
overall=0
for short in wuji21 wuji22 sharpa; do
  task="g1d_${short}_pick_named_block"
  attempt="$run_root/$short"
  mkdir -p "$attempt"
  export DEXHAND_TRACE_DIR="$attempt"
  export ROBODOJO_RUN_ID="${short}_named_$(date +%Y%m%d_%H%M%S)"
  printf '%s running %s\n' "$(date -Iseconds)" "$task"
  set +e
  EVAL_NUM=4 timeout --kill-after=10s 1800s python -u scripts/dexhands/pick_named_demo.py --env_cfg_type "$task" --task_name "$task" \
    --seed 0 --layout_ids 0,1,2,3 --device cuda:0 --device_id 0 > "$attempt/run.log" 2>&1
  status=$?
  set -e
  echo "$status" > "$attempt/exit"
  if [ "$status" != 0 ]; then
    tail -60 "$attempt/run.log"
    overall=1
    continue
  fi
  set +e
  python - "$attempt" <<'PY'
import json,sys
from pathlib import Path
from scripts.dexhands.named_block_contract import audit
folder=Path(sys.argv[1])
reports=sorted(folder.glob('g1d_*_pick_named_block_*.json'))
if len(reports)!=4:
    raise RuntimeError(f'Expected four episode traces, found {len(reports)}')
results={p.name:audit(json.loads(p.read_text())) for p in reports}
(folder/'independent_audit.json').write_text(json.dumps(results,indent=2)+'\n')
print(json.dumps(results,indent=2))
if not all(r["accepted"] for r in results.values()):
    raise SystemExit(1)
PY
  [ "$?" = 0 ] || overall=1
  set -e
done
exit "$overall"
