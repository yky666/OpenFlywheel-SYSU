# Real2Worlds2Real: isolated supplementary example

Paper: https://arxiv.org/abs/2611.31098
Upstream: https://github.com/real2worlds2real/real2worlds2real
Pinned revision: `16f23f194c400220c5907fc5b446606676bd5fbf` (2026-11-29 inspection).

This example installs the three public Python packages and checks the supplied nesting-cups scene with Isaac Sim 5.1. It does not replace BanzhiFlywheel, modify its shared assets, register an expert, or establish reproduction of the paper's task results. Upstream omits task-specific policy backends; G1-D station integration remains future work.

## Installed on 21197

- Runtime: `/home/yangkaiyuan/BanzhiFlywheel-local-cache/real2worlds2real_20261129`
- Source: `upstream/`; private environment: `venv/`; asset: `assets/nesting-cups.usdz`.
- Evidence: `cli_validation.json`, `workflow_{init,status,next}.log`, `source_manifest.json`, `native_smoke.json`, `native_smoke.log`.
- Source-only snapshot: 1798 files, approximately12.4MB; large robot models and optional assets omitted. The pinned nesting-cups USDZ is262307bytes, verified bySHA256 in `upstream.json`.
- Dependency paths are read-only reused from the existing `cloth-qa` (NumPy2.2.6/OpenCV4.12) and `RoboDojo` (Pillow11.3/jsonschema4.26) environments. Only the private overlay receives package installations. Preserve those dependencies or create a fully independent environment when disk capacity permits.

## Reinstall into a fresh directory

```bash
B="$HOME/BanzhiFlywheel-data"
python3 deploy.py --root "$HOME/BanzhiFlywheel-local-cache/r2w-new" \
  --dependency-python "$B/envs/cloth-qa/bin/python" \
  --dependency-site "$B/envs/cloth-qa/lib/python3.11/site-packages" \
  --dependency-site "$B/envs/RoboDojo/lib/python3.11/site-packages"
```

`deploy.py` streams the pinned archive and saves source/configuration/documentation only; it downloads the small cups asset separately and checks its hash. It refuses to overwrite an existing source snapshot. Public examples retain upstream and third-party license terms; no upstream assets are vendored in this repository.

## Run the installed commands

```bash
R="$HOME/BanzhiFlywheel-local-cache/real2worlds2real_20261129"
"$R/venv/bin/real2sim-harness" --help
"$R/venv/bin/calibrated-scene-reconstruction" --help
"$R/venv/bin/astra-station" --help
"$R/venv/bin/astra-e2e" schemas
```

For a native scene smoke, first select an available GPU without interrupting existing jobs:

```bash
export R2W_EXAMPLE_ROOT="$HOME/BanzhiFlywheel-local-cache/real2worlds2real_20261129"
CUDA_VISIBLE_DEVICES=0 "$HOME/BanzhiFlywheel-data/envs/RoboDojo/bin/python" native_smoke.py
```

The native script uses the original USDZ and steps120times at120Hz. It records actual body transforms and finite-state checks. It supplies no robot controller and makes no nesting-success claim. The initial workflow uses the upstream preview, which is demonstration input, not newly collected real-world evidence. No paid model endpoint or physical robot was used.

## Validation on 2026-11-29

All four CLI entrypoints passed; workflow init/status/next passed. Native Isaac Sim5.1 loaded2rigid bodies and3collision prims, completed120physics steps, and recorded finite final transforms. `validation.json` preserves the bounded results. The example scripts pass Ruff lint/format, all1798 source hashes verify, and deployment refuses to overwrite an existing snapshot. The repository-wide check was attempted and stopped because this sparse isolated checkout has no initialized BanzhiFlywheelWeb submodule; it is not reported as passing. Full BanzhiFlywheel integration and paper-policy reproduction are not completed. The shared data volume was nearly full, so this example lives on the separate home-volume cache; it does not delete anyone else's data.

Recommended next integration: wrap one existing accepted BanzhiFlywheel task in the upstream station factory, preserving registered G1-D I/O, asset identities, contact checks and success rules; establish native action replay before policy development. New observation-driven reconstructions additionally need calibrated captures and their own geometry/physics evidence.
