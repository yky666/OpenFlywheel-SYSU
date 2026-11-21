#!/usr/bin/env bash
# CPU checks for every commit, also run by CI (.github/workflows/checks.yml): bash scripts/check.sh [BASE_REF]
# Lints only the Python files changed since BASE_REF (default origin/main; older files predate the formatter), then
# runs the unit tests and the task inventory check. Needs ruff==0.11.7 (as .pre-commit-config.yaml), pytest, numpy,
# scipy, h5py, opencv-python-headless, pyyaml, shapely, rtree, transforms3d and tqdm; the XPolicyLab submodule for the
# trajectory format test, and the BanzhiFlywheelWeb submodule (page, gateway, accounts) for the platform tests. The
# mujoco backend tests skip without mujoco and torch (scripts/requirements-mujoco.txt) and run the eval client end to end
# when Assets/ has the G1-D and a sorting layout.
# GPU checks (scripted demos, collection, replay) run on a server; see scripts/datagen/SKILL.md.
set -euo pipefail
cd "$(dirname "$0")/.."
base="${1:-origin/main}"
git rev-parse -q --verify "$base^{commit}" >/dev/null || base=origin/main
files=$(git diff --name-only --diff-filter=ACMR "$base" -- '*.py' | grep -vE '^(third_party|XPolicyLab|real2sim|scripts/g1d/calib_toolkit)/' || true)
if [ -n "$files" ]; then
    ruff check $files
    ruff format --check $files
fi
git diff --check "$base"
[ -f BanzhiFlywheelWeb/core.py ] || { echo "run: git submodule update --init BanzhiFlywheelWeb" >&2; exit 1; }
python scripts/internal/check_large_files.py "$base"
# The school Web branch has its own gateway, shared-asset and member-access contracts.
web_checks=(src/real2sim_platform/test_split.py src/real2sim_platform/test_asset_store.py)
if [ "$(git config -f .gitmodules --get submodule.BanzhiFlywheelWeb.branch || true)" = "school-web" ]; then
    web_checks=(BanzhiFlywheelWeb/test_*.py)
fi
python -m pytest -q scripts/datagen scripts/scenes scripts/objects/test_manitwin.py scripts/objects/test_gso.py scripts/objects/test_geniesim.py scripts/objects/test_sand3d.py scripts/objects/test_fmb.py scripts/objects/test_object_names.py scripts/objects/test_block_patterns.py scripts/objects/test_block_sorting.py scripts/objects/test_block_atomic.py scripts/objects/test_deformable.py scripts/objects/test_cup_profile.py scripts/objects/test_simready.py scripts/prototypes/test_genie_bridge.py scripts/g1d/test_office_beans.py scripts/g1d/test_pour_half.py scripts/g1d/test_g1d_body.py scripts/g1d/test_randomize.py scripts/g1d/test_pick_bucket.py scripts/datasets/test_ds_apply.py scripts/datasets/test_ds_qc.py \
    env/backends/mujoco src/real2sim_platform/test_server.py "${web_checks[@]}" src/real2sim_platform/test_deformables.py scripts/g1d/test_aurora_integration.py scripts/g1d/xense_gripper scripts/dexhands scripts/inspire scripts/dsw scripts/cluster
python scripts/internal/task_inventory.py --format json --check >/dev/null
if command -v node >/dev/null; then node BanzhiFlywheelWeb/test_dataset_catalog.cjs >/dev/null; fi  # page-side dataset catalog
if command -v node >/dev/null && [ -f BanzhiFlywheelWeb/test_roborsr_ui.cjs ]; then node BanzhiFlywheelWeb/test_roborsr_ui.cjs; fi
echo "checks passed"
