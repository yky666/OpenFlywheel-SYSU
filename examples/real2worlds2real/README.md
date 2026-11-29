# Real2Worlds2Real: isolated supplementary example

Paper: https://arxiv.org/abs/2611.31098
Upstream: https://github.com/real2worlds2real/real2worlds2real
Pinned revision: `16f23f194c400220c5907fc5b446606676bd5fbf` (2026-11-29 inspection).

This standalone example adapts the original nesting-cups scene to the platform-registered G1-D/Dex1-1 robot in Isaac Sim5.1. `g1d_nest.py` executes native motor-controlled grasp, lift, transfer, upright correction, insertion, release and vertical-clearance retreat. `g1d_task_result.json` identifies the qualified run and complete video; the result/asset binding/audit are kept beside it in `results/`.

Upstream's task-specific policy backends are not public. This is an authored G1-D expert adaptation, not reproduction of the paper's policy. The three upstream packages and their bounded tool checks remain available below. The example is independent of Bench and does not modify platform registrations or shared robot/cup assets.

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

All four CLI entrypoints passed; workflow init/status/next passed. Native Isaac Sim5.1 loaded2rigid bodies and3collision prims, completed120physics steps, and recorded finite final transforms. `validation.json` preserves the bounded results. The example scripts pass Ruff lint/format, all1798 source hashes verify, and deployment refuses to overwrite an existing snapshot. The repository-wide check was attempted and stopped because this sparse isolated checkout has no initialized BanzhiFlywheelWeb submodule; it is not reported as passing. Paper-policy reproduction is outside this standalone native-task adaptation. The shared data volume was nearly full, so this example lives on the separate home-volume cache; it does not delete anyone else's data.

## G1-D native nesting task

`g1d_nest.py` is the task adaptation, not a CLI demonstration. It references the platform's existing `shared-assets/Assets/Robots/g1d/usd/g1d_dex1.usd`, uses the corresponding URDF for bounded IK, and applies the registered G1-D/Dex1 drive settings and collision filters. Both original cups keep their geometry, mass, SDF colliders and materials. Only their initial worktable placement is adapted. No attachment, cup pose reset after initialization, or scripted cup trajectory is used.

The expert pinches the blue cup's rim using real opposing pads, lifts it, transfers it over the white cup, corrects measured cup tilt, inserts62mm below the receiving rim, opens the fingers and withdraws. Native contact and gravity complete seating. Qualification requires15 consecutive held-lift frames with positive bilateral native impulses, at least51mm insertion, lateral error below22mm, both cups upright within5degrees, white-cup displacement below10mm, a released hand, positive native cup-support evidence and30 stable frames. A proven support receipt remains valid during PhysX sleep only while that exact contact remains active; CONTACT_LOST invalidates it. The three contact-lifecycle regressions cover this behavior.

```bash
B="$HOME/BanzhiFlywheel-data"
R="$HOME/BanzhiFlywheel-local-cache/real2worlds2real_20261129"
E="$R/integration/examples/real2worlds2real"
OUT="/data2/yangkaiyuan/real2worlds2real_20261129/my_fresh_run"
env -u CUDA_VISIBLE_DEVICES R2W_GPU_INDEX=1 "$B/envs/RoboDojo/bin/python" "$E/g1d_nest.py" \
  --asset "$R/assets/nesting-cups.usdz" \
  --robot-root "$B/shared-assets/Assets/Robots/g1d" --output "$OUT" --capture
"$B/envs/RoboDojo/bin/python" "$E/audit_g1d_nest.py" "$OUT"
```

Choose a GPU with sufficient free memory; the output directory must be new. Each run keeps `result.json`, `trace.json`, native contacts, an asset/hash binding, the scene layer and full video. Replays use the exact recorded motor targets and recheck native completion rather than calling the expert again:

```bash
env -u CUDA_VISIBLE_DEVICES R2W_GPU_INDEX=1 "$B/envs/RoboDojo/bin/python" "$E/g1d_nest.py" \
  --asset "$R/assets/nesting-cups.usdz" \
  --robot-root "$B/shared-assets/Assets/Robots/g1d" \
  --output /data2/yangkaiyuan/real2worlds2real_20261129/my_fresh_replay \
  --replay "$OUT/trace.json" --capture
```

The native solver advances at240Hz, with eight physical steps per30Hz motor control. The recorder captures one actual viewport frame per control; a frame-count mismatch fails qualification. Select `--view detail` for a close view, or omit it for the full robot view. Each process records one camera. No frame interpolation, playback speed change or cup pose playback is used.

Dex1-1 uses the platform's common-motor lag limiter: both fingers receive the same target, at most2mm beyond the lagging measured finger while closing. The cup layout leaves the other cup outside the gripper's initial approach. Asset and controller snapshots remain separate from failed candidates. This is one authored simulation worktable; it does not establish scene reconstruction, learned policy performance or hardware validity.

Current artifact entry: `~/BanzhiFlywheel-local-cache/real2worlds2real_20261129/results` (a symlink to the user-owned `/data2/yangkaiyuan/real2worlds2real_20261129`). Legacy attempts are diagnostic only; qualified evidence and video are identified by `g1d_task_result.json` in this example directory.

## Completed native task

The qualified Dex1-1 expert run is `run_artifacts/attempt33`:1257 controls /41.9seconds /1257 decoded video frames at1x. The blue cup reaches98.823mm insertion with0.0325degree tilt, stays stable415frames, and the hand finishes fully released and clear. Native positive bilateral pad forces prove407 held-lift frames. No forbidden robot/table or robot/receiving-cup contact is recorded. `results/expert/` preserves the actual result, independent audit, source-asset bindings and frozen controller hashes; `results/final.jpg` shows the completed state.

Full traces, original frames, USD scene, diagnostics and videos remain under the server artifact directory via ignored `run_artifacts/`; they are not vendor assets committed to Git. The full-body video is `run_artifacts/g1d_nesting_overview.mp4`. `g1d_task_result.json` is the authoritative artifact manifest. Earlier attempts include known failed recording clocks and withdrawal collisions and must not be substituted for this qualified run.

Recorded-motor replay `run_artifacts/replay34` independently passes the same task and1257-frame audit. Its maximum joint-state deviation is recorded in `results/replay/independent_audit.json`. The combined full-body plus close-view video is `run_artifacts/g1d_nesting_complete.mp4` (41.9s,30fps,1x).

## G1-D / Aurora Lite V7

Use the same task expert and stages with `--robot-variant aurora` and the registered `g1d_aurora_lite_ws` root:

```bash
env -u CUDA_VISIBLE_DEVICES R2W_GPU_INDEX=1 "$B/envs/RoboDojo/bin/python" "$E/g1d_nest.py" \
  --robot-variant aurora \
  --asset "$R/assets/nesting-cups.usdz" \
  --robot-root "$B/shared-assets/Assets/Robots/g1d_aurora_lite_ws" \
  --output /data2/yangkaiyuan/real2worlds2real_20261129/my_fresh_aurora --capture
"$B/envs/RoboDojo/bin/python" "$E/audit_g1d_nest.py" /data2/yangkaiyuan/real2worlds2real_20261129/my_fresh_aurora
"$B/envs/RoboDojo/bin/python" "$E/audit_aurora_contacts.py" /data2/yangkaiyuan/real2worlds2real_20261129/my_fresh_aurora
```

The profile references the registered V7 body USD/URDF and reads the TCP from `right_aurora_tcp_fixed`; it uses the Aurora40N/jaw limit,0.07m/s/jaw speed limit and10kN/m drive stiffness. Its opening convention is opposite to Dex1-1:0closed,0.0425m/jaw fully open. A common-motor target lag estimates up to20N preload (below the40N drive cap); it is a simulation control setting, not hardware force calibration. Cup friction/mass/geometry remain untouched. Fixed rigid-assembly collision filters mirror the platform, while external gel and cup contacts remain active. The registered mount/TCP are CAD-derived; their hardware calibration status remains as declared in `model_contract.json`.

The native qualification run `run_artifacts/aurora04` completes1301controls/43.367seconds,404 positive bilateral held-lift frames and415 final stable frames. Insertion is98.832mm; final tilt0.0407degrees. The contact audit measures maximum gel overlap0.0857mm and cup-cup overlap0.0886mm, within the0.25mm numerical budget; no non-gel target collision or gripper/receiving-cup collision is recorded. These are native-collision measurements, not a claim of zero numerical overlap. Small native results are in `results/aurora_native/`; final video runs are selected by `aurora_task_result.json`.

The four-channel `tactile_contacts.jsonl` associates native gel contact impulses/estimated mean scalar loads with the exact control frame/time. It contains no synthesized calibrated tactile image. Full per-contact positions/normals/impulses are in `contact_samples.json`.

See [IMPORT_GUIDE.md](IMPORT_GUIDE.md) for the actual expert inventory, existing native-action replay, external scene requirements and the adapters still needed for generic CSV/LeRobot or human-video input.

Aurora full-body expert capture `run_artifacts/aurora05` and close-view native motor replay `run_artifacts/aurora06` both pass task, contact and1301-frame video audits. Motor targets and measured joint states match exactly (maximum differences0); `results/aurora_video_alignment.json` binds the two views. The full43.367s/1x/30fps side-by-side video is `run_artifacts/aurora_nesting_complete.mp4`; `aurora_task_result.json` includes its SHA256.

## Registered-room nesting pilot (not a five-task transfer acceptance)

`registered_scenes.json` binds the office, counter, Shanghai lab, measured school_v2 source (task validation pending) and Shenzhen lab to the platform Room assets. `scene_inputs/` freezes their original robot setup configs. Room collision geometry is retained; the demonstration cube is not added. Task cup placement is transformed relative to the registered robot base. The older pilot adapted school lift for cup reach. The current measured school_v2 binding instead retains its supplied zero-lift/calibration setup and requires new per-task validation.

Initialization applies and settles the robot posture while cups are inactive, then activates the untouched dynamic cups and lets gravity settle them before the episode. This avoids cup impulses from the imported robot's reset posture. The counter starts20mm above its tabletop and settles naturally. No object pose/velocity is commanded during the episode. The5mm-higher Dex1-1 candidate did not resolve all contact checks and is not a qualified universal grasp. The successful insertion, opening,120mm vertical clearance and lateral retreat stages remain shared.

```bash
RUN="/data2/yangkaiyuan/my_fresh_nesting_suite"
"$B/envs/RoboDojo/bin/python" "$E/run_registered_suite.py" \
  --output-dir "$RUN" --platform-root "$B" \
  --asset "$R/assets/nesting-cups.usdz" --gpus 0,1 --max-per-gpu 2
```

The queue freezes sources, verifies native task/contact QA and encodes complete H264 videos. Resume with `--plan <suite_state.json> --source-dir <frozen source>` instead of `--output-dir`. The pilot case state remains in `run_artifacts/five_scenes/suite_state.json`. It was not fully qualified and is not evidence that the five existing Bench tasks have transferred.

For rendering efficiency, the suite advances seven native physics-only ticks and one rendered tick per control. Every tick is asserted at240Hz; controls and both viewport videos remain30Hz/1x. The two camera readbacks are captured from the same physical step, with no action replay, retiming or interpolation used for the paired views.

## Existing Bench expert reuse and corrected task scope

The requested platform tasks are phone placement, bottle-cap unscrewing, cup-to-cup bean pouring, folder insertion into the rack, and two towel folds. The nesting example is separate. `expert_reuse_catalog.json` records actual source-adapter entry points and gaps, rather than claiming arbitrary-gripper migration or25/25 qualification.

The platform source checkout already has task-specific Aurora pouring/phone/unscrew/cloth adapters. The existing folder executor still selects flat desktop folder return, not the rack-insertion task; the latter's hand-bound audit also contains Dex-specific geometry selection. Both dispatch and contact geometry QA need explicit adaptation before it counts as rack transfer. One archived office Aurora pouring case has native and standard-QA success; it does not establish the rest of the matrix.

School is now bound to the user's measured `real_scene4_school_v2` from `liujzh33/G1-D-sysu` at11f05aa4. Its room/table dependencies load without missing assets;14 colliders are present. Table height is0.758m and robot/camera setup follows the new source. The source is imported privately; shared platform assets are not overwritten and new-task validation is pending. Older four-panel school videos cannot qualify this revision. Source intake evidence is in `results/school_v2/source_validation.json`.

`registered_room_pilot_state.json` preserves the stopped nesting pilot honestly. It is separate from five-task expert reuse, and its old-school videos do not qualify measured school_v2. No new nesting jobs are being dispatched.
