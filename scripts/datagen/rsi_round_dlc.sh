#!/usr/bin/env bash
# RSI step 7 for one round on PAI-DLC (rsi/AGENTS.md section 5.3), run from a DSW host in a login shell:
# stage the round's LeRobot v3 release, train M_r from M_{r-1} on DLC, finalize, push M_r to the eval host.
#   RUN_ROOT=/mnt/data/<user>/rsi-dlc/rsi-<name> PUSH=<alias>:<models dir> bash scripts/datagen/rsi_round_dlc.sh <round>
# LEROBOT: the round's release (default $RUN_ROOT/lerobot/round<RR>, the OSS copy; or modelscope:<owner>/<repo>).
# A round already in $RUN_ROOT/lerobot/datasets.jsonl is not staged again. From rsi/train_selection.json's from_round
# on, train reads only the selected episodes (needs XPolicyLab's reader with episode_allowlist); the selection report
# is in the job dir and in $WORK/r<RR>/dlc-<job>/.
set -euo pipefail
r=${1:?usage: rsi_round_dlc.sh <round>}
rr=$(printf %02d "$r")
: "${RUN_ROOT:?}" "${PUSH:?}"
LEROBOT=${LEROBOT:-$RUN_ROOT/lerobot/round$rr}
WORK=${WORK:-/mnt/workspace/rsi-train/runs}
NODES=${NODES:-4}
GLOBAL_BATCH=${GLOBAL_BATCH:-128}
STEPS=${STEPS:-3000}
init=$RUN_ROOT/models/M_$((r - 1))
cd "$(dirname "$0")/../.."
train=(python -u scripts/datagen/rsi_train.py)
echo "[round_dlc] $(date '+%F %T') round $r: $LEROBOT, init $init, $NODES nodes, batch $GLOBAL_BATCH, $STEPS steps"
echo "[round_dlc] code $(git rev-parse --short HEAD), XPolicyLab $(git -C XPolicyLab rev-parse --short HEAD)"

name=${NAME:-$(basename "${LEROBOT#modelscope:}")}
if grep -qs "\"name\": \"$name\"" "$RUN_ROOT/lerobot/datasets.jsonl"; then
    echo "[round_dlc] $name already staged"
else
    "${train[@]}" stage --run-root "$RUN_ROOT" --round "$r" --init "$init" --lerobot "$LEROBOT" --name "$name"
fi
"${train[@]}" train --backend dlc --nodes "$NODES" --global-batch "$GLOBAL_BATCH" --run-root "$RUN_ROOT" \
    --round "$r" --init "$init" --steps "$STEPS" --work "$WORK"
"${train[@]}" finalize --run-root "$RUN_ROOT" --round "$r" --init "$init" --work "$WORK"
"${train[@]}" push --model "$WORK/models/M_$r" --dest "$PUSH"
echo "[round_dlc] $(date '+%F %T') M_$r done"
