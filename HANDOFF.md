## 2026-11-18 Complete recorded triangle audit and fast geometry module
Office all1350 recorded frames,58081 nodes and115200 triangles per frame contain30 intersecting frames,3813 pair-frame events and at most182 pairs.29 frames surround first-fold placement/release and1 occurs during second approach. The data/replay QA still passes its registered contract, while Bench and registry explicitly retain the physical issue.
Added conservative cKDTree sphere/AABB candidate pruning and triangle separating axes, including coplanar contact and explicit shared-vertex exclusion. Degenerate or oversized candidate sets use the installed reference implementation. All1350 Office frames and every3813 intersecting pair identity match Open3D0.20 exactly. Production critical-frame probes match too.
Full CPU/UI gate passes751 tests,14 skips,422 subtests including the updated registry. First-fold6mm terminal-clearance source is running in explicit referencefloat32 mode. Counter1370-control source and45.7s2.20x browser-verified video are public; its official1370-row/4110-frame AV1 export and independent data audit pass, with fresh native replay still running.

## 2026-11-18 Recorded cloth triangle audit and first-fold clearance
Office full recorded-action replay and all5 standard data QA stages still pass, but the supplementary30Hz triangle audit has found real local self-intersections around first placement. Critical-frame two-sided plane tests confirm transverse crossings, with typical maximum plane-straddle extent0.33mm; release clears those sampled crossings. Bench evidence now exposes the physical issue explicitly.
Added optional first-fold terminal vertical clearance over the final quarter of the corner arc, default zero. Regression proves exact earlier45/60 Cartesian samples, unchanged XY targets and the configured final height increment. Full CPU/UI gate passes739 tests,14 skips,422 subtests. No material/contact parameter or task threshold changes.
Next native source dex1_g1d_cloth_first_clear6_v2 compares6mm first-tail clearance in the reference Office float32 execution mode, with frozen override/actual dtype provenance. Counter spread15 source completed1370 controls,28.06mm final error and independent geometry/contact audit; its45.7s2.20x video is public while fresh replay/standard export run.

## 2026-11-18 Shenzhen full-opening clearance
The recorded Shenzhen partial-release case stops before full jaw opening because left finger2-mid intersects right finger2. Offline reconstruction reproduces it. Separating the released hands10mm outward on each side passes all24 motion samples and61 jaw-stroke samples with26.08mm minimum table clearance.
Shenzhen Dex1 now separates both measured TCPs after vertical retreat while retaining the partial jaw openings, checks both measured poses, then opens fully. Other scenes retain a zero separation default. Full CPU/UI gate passes738 tests,14 skips,422 subtests. Native cloth shape, collision and fresh replay still require complete validation.
Next source dex1_g1d_shenzhen_lab_cloth_clear_open_v10. Shanghai3mm/6mm terminal-clearance comparisons and Counter15mm post-capture spread are running with standard-data/fresh-replay chains. Office full1350-control replay and five data QA stages pass; all-recorded triangle self-intersection audit is supplementary and still running.

## 2026-11-18 Counter post-capture spreading
Counter staggered pickup now acquires both second-fold layers natively,17 left/16 right nodes. The full controller stops before delivering a colliding arc at frame54, left gripper base versus right finger. Reconstructing the recorded post-grasp state reproduces the same failure.
An optional right-corner15mm outward-Y spread after both captures passes18 production-timed Cartesian samples plus all144 arc frames, with3.775mm minimum table clearance. Counter enables this bounded CAD-checked step before deriving actual held-corner offsets. Other profiles use the zero default. Native cloth response and fresh replay remain required.
Full CPU/UI gate passes737 tests,14 skips,422 subtests, including parked-left targets, no target mutation, measured pose checking and invalid spread inputs. Next source dex1_g1d_counter_cloth_spread15_v3. Shanghai equal release0.04/0.035 completes both folds but final shape fails42/48mm;3mm/6mm terminal-clearance comparisons run separately. No acceptance criteria were changed.

## 2026-11-18 Counter staggered corner pickup
Canonical Counter still stops1160 controls because the right gripper misses the lower layer. CAD pad-face analysis finds a reachable raised two-layer patch further inside the overlapping outer corner. Simultaneous pickup there collides with the left palm; sequential left capture/30mm lift and a40mm right outside-X approach pass every offline command plus both closing sweeps.
Counter now parks the right tool200mm above its pickup, acquires/lifts the left corner, re-observes the right material pair, approaches from outside the moving edge and then closes the right jaw. Both-layer contact gates and full CAD command checks run throughout. The shared default simultaneous closure is retained with regression tests; Counter remains a native candidate until complete physical/data acceptance.
Full CPU/UI gate passes736 tests,14 skips,422 subtests. Next full2.5x case dex1_g1d_counter_cloth_staggered_v2. Existing first-fold geometry is retained, with speed bounded by registered joint limits. Entry runs/dex1_bench_speed_20261117/offline_counter_stagger_x40/staggered_pickup_guard.json; last checked static right-layer coverage margin0.983mm.

## 2026-11-18 Shanghai equal-increment release
Continuous-start Shanghai completed1358 controls with no controller collision. The first1038 state/action rows match its previous source exactly; placement shape passes19.89mm but release/retreat relaxes to39.02mm and final acceptance fails. Corner P95 extra rise remains below0.51mm.
Added per-hand equal normalized release increment, actual per-hand opening checks and partial-opening retention during vertical withdrawal. Shanghai uses increment0.04, then fully opens above the observed stack. Both folding controllers and their final targets are retained. Far-edge inset is now an optional scene parameter for Counter grasp diagnosis; its default remains10mm.
Full CPU/UI gate passes734 tests,14 skips,422 subtests, including unequal-start equal-stroke speed and measured-opening regressions. Next full native case dex1_g1d_lab_cloth_equal_release_v3 requires complete acceptance and fresh recorded-action replay before promotion.
Office qualified proof now includes all14 registered gripper links over1349 recorded post-action states: max CAD depth0.272mm, pose alignment0.157mm, zero events deeper than1mm. Source/fresh full joint rows and cloth nodes match exactly. Accepted Office data-QC episode was published through the official qc_publish/r2s flow; its three1350-frame videos verified.

## 2026-11-18 Shanghai second-arc start continuity
Canonical Shanghai source stopped1038 controls before executing a colliding second arc. Recorded post-grasp pose clears CAD, but the analytic arc resets left corner2.26mm horizontally/4.52mm downward and right corner1.70mm downward. Reconstructing the old arc reproduces the same frame1 palm/finger collision.
Shanghai Dex1 second arc now quintic-blends measured start residuals into the existing final fold geometry. The option is scene-specific; existing helper defaults retain their earlier point calculations. Production offline reconstruction passes all144 frames with1.977mm minimum table clearance. Native full two-fold and independent recorded-action replay remain required.
Full CPU/UI gate passes732 tests,14 skips,422 subtests. Both measured-start continuity and unchanged final target have regression coverage. Entry runs/dex1_bench_speed_20261117/{shanghai_arc_start_diagnosis.log,shanghai_continuous_arc_production_guard.log}; next native attempt dex1_g1d_lab_cloth_continuous_arc_v2.

## 2026-11-18 Office cloth full QA verified
New Office source dex1_g1d_cloth_float32_v1 passes all5 standard QA stages:1350 controls, exact arm/body and58081-node trajectories in fresh recorded-action native replay, gripper maximum2.98e-8,1350 numeric rows and4050 decoded AV1 camera frames. Source inputfloat32 is restored explicitly; replay includes phase context and fresh contact-qualified no-slip attachments.
Full45.03s three-camera and third-person expert videos plus independent native replay/inline proof are live on Bench. Actual Chrome source selection, playback, tail seek, proof download and mobile layout pass; public Workers metadata200 and MP4 Range206 verified. All recorded cloth-node fingertip/table penetration is zero; physics-substep triangle intersection remains pending. Registry marks local QA passed and distribution pending.
Old Office source still has normalized gripper divergence atfloat64; Shanghai legacyfloat64 replay stops594/1351 at first-fold shape; Counter legacyfloat64 consumes1538 but task fails. New canonical float32-value/float64-input Shanghai and Counter sources are running with automatic independent audit, standard export and fresh replay after native success.
Entry runs/dex1_bench_speed_20261117/{cloth_qa_browser_qualified_office.json,run_canonical_cloth_qa.py}; source91859b07 pushed. Native collectors dex1_g1d_lab_cloth_canonical64_v1 and dex1_g1d_counter_cloth_canonical64_v1 have separate QA logs/result files.

## 2026-11-18 cloth recorded-action replay and standard data QA
Added recorded-command native replay and optional3D body channels through the official16D XPolicyLab converter. Original Office/Shanghai/Counter datasets pass all4240 numeric frames,12720 decoded AV1 frames and independent raw audits. A new1350-control Office expert also passes native geometry/contact, zero recorded fingertip/table penetration and standard export; its independent native replay is running.
Corrected duplicated observations, actual runtime config/manifest metadata, finger velocity audits and export provenance. Replay restores source interpolation input dtype; canonical future commands use recorded float32 values promoted to float64. A float32-produced Office trajectory replays within2.98e-8 state deviation; legacy sources are being checked with restored float64 inputs on GPUs0–2 and the new Office source on GPU3.
Bench now serves complete corrected replay videos and inline downloadable QA proofs. Actual browser playback/tail seeking, HTTP206, proof download, all5 task tabs and mobile layout pass. V2 replay failures remain explicitly failed while these replacement checks run; physics-substep triangle self-intersection is pending.
Full CPU/UI gate passed731 tests,14 skips,422 subtests including the metadata-preservation regression. Entry runs/dex1_bench_speed_20261117/{standard_qa,cloth_qa_browser_verification.json}; new attempts end in_replay_float64_v3 or cloth_float32_v1_replay_v1.

## 2026-11-17 second-fold terminal clearance
School pilot adds10mm clearance through a quintic blend over the final quarter of the second-fold arc, then uses partial opening, vertical withdrawal and full opening above the stack. Earlier arc geometry retained; other scenes await a successful School native run before prior transfer.
718 tests,14 skipped,422 subtests and all UI suites pass. Regenerated School native-grasp arc passes180 CAD command frames with2.098mm minimum table clearance. Native shape/contact/release validation remains pending.
Entry runs/dex1_bench_speed_20261117/multiscene_repair_queue.json, School attempt dex1_g1d_school_cloth_tail_clearance_v11. Existing foreign training PIDs3538483–3538486 remain active after their allocation spike caused V9 PhysX startup OOM; queue resumes after those processes exit.

## 2026-11-17 partial opening after School fold
School V8 completed both corner folds with bilateral two-layer acquisition. Shape P95 rose18.9→43.4mm during full opening, then settled41.6mm. New School/Counter release opens to0.12, confirms detachment, clears observed stack vertically, then fully opens. Earlier folding commands preserved.
717 tests,14 skipped,422 subtests and all UI suites pass. School V9 native verification waits for GPU memory.

## 2026-11-17 remaining Dex1 scenes
School native cloth acquired both second-fold corners and reached release. Shenzhen70deg missed the lower layer at the far corner;35deg/150deg office prior passed fresh-checkpoint approach and closing geometry and is queued for native contact validation. First-fold source preserved.
School folder177deg middle-slot endpoint and full carried guide pass existing2mm CAD buffers offline. Native verification queued; other rack scenes lower the column before entry, with Office retaining its feasible lateral grasp. Full native videos publish only after audit.
716 tests,14 skipped,422 subtests and all UI suites pass.

## 2026-11-17 Remaining cloth scenes and rack insertion
School/counter/Shenzhen cloth now reuse their historical scene-specific70-degree second-corner priors; the previously transplanted office35-degree overrides caused IK/closing collisions. Preserve the first fold and reuse the verified smooth release/vertical withdrawal. Fresh full native2x runs are queued in runs/dex1_bench_speed_20261117/multiscene_repair_queue.json.
School rack V14 reuses native54053 central grasp and477-control low-torque turn. Added bounded per-profile initial lift/column timing, vertical grasp offset,2900-control budget and4mm final seating with a dwell; column commands retain60mm/s headroom under the unchanged native position/speed/tracking gates. Fresh run uses prior timing to validate the finish before retiming.
Other four rack scenes share that prior with table-relative column heights and complete scene recertification. Their fresh full episodes are queued alongside the three cloth scenes. Native outcomes and complete video publication remain pending; successful samples run independent audits before official Bench publication.
Full CPU/UI gate passed716 tests,14 skips and422 subtests on the final source. No material, asset geometry, physical acceptance threshold or other user's processes changed. Renderer-failure PID3501759 belonged to this task and was reaped to recover its GPU memory.

## 2026-11-17 Cloth release and withdrawal repair
Office V9 and Shanghai V10 completed both folds and release, each 1351 controls / 1352 video frames at 30fps, 45.07s; final shape P95 is 22.96/21.63mm. Complete three-view and third-person videos are published and selected by default in RoboRSR Bench. Actual timing ratio is 2.12x against the older complete 95.57s R18 motion recording, whose final shape failed.
Saved arm and gripper commands before the modified release match successful V6 exactly in both scenes (1206/1207 controls, zero difference). Second-fold release uses measured per-hand openings, a 40mm/s quintic profile, actual-open confirmation and vertical stack clearance. First-fold action function matches V6.
Independent recorded geometry/contact/material/URDF checks passed. All 30Hz cloth nodes show zero fingertip/table penetration; corner-region P95 extra height peaks at 0.32/0.86mm during release. Some release relaxation persists. Cloth uses actual-contact-qualified no-slip attachments; physics-substep triangle self-intersection and recorded-action replay remain pending.
CPU/UI gate passed 714 tests, 14 skips and 422 subtests. Live browser checks played both complete videos, the release segment and final frames at 1x; public MP4 Range returns 206. Evidence and full recordings are in runs/dex1_bench_speed_20261117/cases/dex1_g1d_cloth_2p5x_v9 and dex1_g1d_lab_cloth_2p5x_v10. Initial Shanghai renderer failure recovered by GPU1 retry.


## 2026-11-17 Dex1 five-task speed and rack repair
Office, school and Shenzhen beans completed in 14.1/15.6/20.77 s at actual 2.92/2.88/2.12x, independently audited and published as complete 30 Hz videos. Recorded-action replay QA remains pending.
Hardware URDF joint constraints remain authoritative. Rack candidates use deeper grasps and scene-specific reachable upright endpoints. School loaded pickup adds 20mm forward displacement to clear the torso, with native completion pending. Rejected actions are never dispatched and now preserve prior recordings.
Office/Shanghai cloth completed both folds and release in 43.23/43.53 s; stored contact evidence and all recorded robot poses passed independent audit, full videos are public. Cloth physics-substep self-intersection remains pending. Cloth uses contact-qualified native no-slip attachments. Both releases wait for actual opening and retreat above the observed stack. School 2.5x compact-fold corner approach passes the full offline command guard with pre-pinched hover; native retry pending.
Latest CPU gate passed 713 tests, 14 skips and 422 subtests. Phone remeasures its held pose above the box, then uses a geometry-certified 0.90 Dex1 opening with jaw-rate-bounded release. Native cap release now settles before separation and reduces bottle preload only after thread disengagement; Counter held-lift reached only 48.3mm against the existing 50mm gate, so its TCP lift now requests 70mm. Shenzhen phone now releases inside the cavity but fails the unchanged continuous angular-speed stability gate; an explicit 32-position/8-velocity contact-solver layout trial is queued without material or geometry changes. Full retries pending. Remaining speed scene/task pairs and cloth replay verification continue in runs/dex1_bench_speed_20261117.

# 2026-11-16 Aurora Lite expert collection
Scope confirmed by user: phone, unscrew, cup-to-cup beans, folder return and two-fold towel, all expert/train across five scenes. Formal accepted count remains zero.
Three nominal-mount native cup candidates succeeded (office 1590, Shanghai 1558, Shenzhen 1578 controls) under the extended 80 s diagnostic budget; original budget 20 s. All four simulated tactile pads recorded. Phone, folder and unscrew source expert adapters now run with the registered V7 tool; their complete native successes remain pending. Aurora towel modules and five scene configurations are implemented, with native validation pending.
Recovered 152 CAD/source/preview files from sys01:/mnt/data/yangky/g1d/assets/grippers to /home/yangkaiyuan/BanzhiFlywheel-local-cache/aurora_bench_20261116/mount_recovery_20261116, SHA256 verified against the old host and transferred archive. V2-V7 camera/flange assemblies retained. User confirmed V7 integrated flange/camera bracket. V7 CAD rebuild uses a 75 mm normalized mount and a 180-degree camera-up mounting index. Bare gripper/contact geometry is retained; added housing/adapter mass is estimated. Office V7 camera-up cup v3 succeeded natively in 1263 controls (42.1 s), four simulated tactile channels independently audited and packaged; formal acceptance remains pending.
Latest full CPU gate passed 635 tests, 14 skipped and 420 subtests on 2026-11-17. Folder and screw failed-attempt videos and tactile exports are now published. GPUs0–3 now authorized by user. Fifteen rigid-task scene candidates run or wait in runs/aurora_bench_20261116/grasp_fix_queue.json across all four cards. Native grasp repair validation and the Aurora towel runtime remain pending.

## 2026-11-15 Receiver Cartesian alignment
- Source cup native 100 mm lift passed; receiver alignment joint chord swept thumb through the original cup wall at frame 1126.
- Divide final receiver approach into <=10 mm Cartesian targets, live mesh certification and measured pose waits.
- Preserve original cup walls, contact rules, actuator limits, particle success and complete-task/QA gates.
- Both real cameras for failed 1126-frame attempt are rendered and published; no complete native success yet.
# Project Handoff

更新时间：2026-11-12

本文件只放**当前状态、待办和下一步入口**。每个会话结束时在「最近任务」顶部加一段（5 行以内，写分支 / PR、结果、验证、遗留），并更新受影响的状态和待办；超过一周的任务段落连同细节移到 `docs/history/handoff/<周>.md`（见文末「历史归档」）。和代码、Git、测试结果冲突时以后者为准，并改正本文件。平台运维细节（端口、账号、隧道）在本机 `.agent/ops.local.md`，不入库。

## 当前目标

- **G1-D Real2Sim 三条流水线**：物体 / 场景孪生 → 仿真数据生成 → 外部训练的 checkpoint 回到本仓库做仿真评测（训练在仓库外：DLC / `dsw-*`）。
- **倒豆子 Plus**：五维泛化 `g1d_pour_beans_plus_1000` 和窄泛化对照组 `g1d_pour_beans_plus_narrow_1000` 各训了 OpenWAM 6k，在 9 个分级基准上严格成功 31% 和 18%（G0 61% / 67%，G3 3% / 0%）。失败归因在 `docs/pour-beans-plus-failures-20261109.md`；下一轮按配方 `scripts/datagen/recipes/g1d_pour_beans_plus_r1_500.json` 采 500 条，再和 DLC 上 6k / 20k 恒定学习率的两个作业（`dlc1hatdl7u9d6fq`、`dlc1k2pbez1184uq`）比较。
- **榜单冲分**（10-22 起）：上游 54 个 dual X5 任务的 OpenWAM / pi0.5 基线 10-22 16:35 停在 6/54，是否续跑等用户决定；RSI 协议见 `rsi/AGENTS.md`。

## 项目状态

- **机器人** G1-D + Dex1-1 夹爪：双臂 7 自由度 + 两指夹爪，关节角控制 30 Hz，数据和策略用 16 维 [L7, LG, R7, RG]。桌面版 `g1d`（腰、升降是可选动作键），移动版 `g1d_mobile`（再加差速底盘 `base_velocity`）。夹爪每指刚度 3.6e4 N/m、上限 55 N、限速 0.064 m/s，两指联动；这些都是按真机估算的，没做系统辨识。另有四套灵巧手版本和极光 Lite 夹爪，外观加了黑色底盘面板、防撞条、激光雷达、肘部端盖（只用于显示）。契约见 `scripts/datagen/CONTRACT.md`，构建 `python scripts/g1d/build_asset.py`。
- **场景**（`real2sim/scenes/`，env 配置）：办公室 `g1d`（`real_scene1`，11-06 按照片重对齐成第三版，见「最近任务」）、吧台 `g1d_counter` / `g1d_counter_mobile`（带客区和岛台）、上海实验室 `g1d_lab`、深圳实验室 `g1d_shenzhen_lab`（唯一有卷尺尺度的）、学校绿幕桌 `g1d_school`。四个「完备」场景有手机照片叠图和 RTX 对色（吧台叠图 9.1 px 不通过）；都还没有机器人相机叠图，`scripts/scenes/acceptance.py` 全部 pending。新场景先在平台登记，再按 `real2sim/scenes/SKILL.md` 建模。
- **物体**：来源和匹配程度看 `real2sim/ASSETS.md`；按平台登记建模走 `scripts/objects/SKILL.md`。共享库有 Real2Sim 孪生、积木库 `Object/Blocks/`、RoboDojo 官方、NVIDIA SimReady、AgiBot GenieSim；FMB 插块与装配 `Object/FMB/`（452 件，`scripts/objects/fmb.py`，资产库 release 15，平台「FMB 插块与装配」库）；指令名称（大类 + 中英各 3 级）在 `scripts/objects/object_names.json`，覆盖共享库全部物体。Sand3D 公开刚体（`scripts/objects/sand3d.py`，`Object/RoboDojo/Rigid/sand3d_<family>/`，质量和凸包是估计值，`runtime_ready` false）：1389 件登记在平台「Sand3D」分组，其中通过落地检查的 967 件已入资产库（release 13），422 件待复核。倒豆可用杯子：138 件里 128 件能装豆。豆子有两种：PBD 粒子，以及刚体椭球 `granular`（变体任务 `g1d_pour_beans_half_cup_rigid`）。
- **任务**：G1-D 自定义任务约 20 个（`task/RoboDojo/tasks/g1d_*`），脚本专家 `scripts/g1d/scripted_demo.py`；平台上的任务定义、指令和采集轮次在 `real2sim/tasks/`、`real2sim/collections/`。主力是倒豆系列（量杯、倒半杯、Plus）和积木系列（照图搭积木 10 个造型、6 个原子任务、按卡片分拣）。
- **数据**：全部登记在 `scripts/datagen/registry.json`（含位置、发布地址、验收、专家版本 `expert`）。专家版本登记在 `scripts/datagen/experts.json`；平台不做人工质检，合格就是严格判据成功且没被标记问题。最近的是 `g1d_pick_anything_5056`（按名字拿任意物体，ModelScope 私有 + OBS，平台 `pick_anything@v1`）、`g1d_pour_beans_plus_1000`、`g1d_pour_beans_plus_narrow_1000`、`g1d_pour_beans_plus_v2_505`（ModelScope 私有 + OSS tar）；积木 7 份、分拣 2 份还没上传（`incomplete`）。
- **仿真后端**（`env/backends/README.md`）：默认 `isaacsim`（Isaac Sim 5.1 + PhysX，数据集和成绩都用它，行为未变）；`mujoco`（MuJoCo 4.0，CPU，仅 G1-D 刚体任务）；`isaaclab_newton`（Isaac Sim 6.2 + IsaacLab 3.0，Newton + MuJoCo-Warp，环境 `5090-2:/data/robodojo-runs/isaacsim6-spike-20261102/env`）。`--sim-backend` / `ROBODOJO_SIM_BACKEND` / sim 配置 `backend:` 选择。
- **测试基准**（平台「评测 · 测试基准」）：`pour_beans_plus@v1`（325 个布局，seed 1320–1328，清单 `real2sim/tasks/g1d_pour_beans_plus/benchmark.json`；子集 G0–G3 计分，5 个单维诊断不计分，取代按组的 9 个 `pour_beans_plus_*@v1`）、`block_pattern@v1`、`block_sort@v1`、`pour_beans@v1/v2`、`pour_mcups_eps380@v1`、`robodojo@v1`（上游 54 任务）。
- **平台 BanzhiFlywheel**（`src/real2sim_platform/`，页面 / 网关 / 账号 / 数据后端 / 资产库在子模块 `BanzhiFlywheelWeb/`）：阿里云网关 `r2s-gateway` + `5090-2` 仿真后端（`r2s deploy <sha>`，只读 release + 状态目录 `/data/r2s-platform/state/`，每小时备份到 `dsw-1`）+ `dsw-1` 数据后端和长期资产库（`split.sh gateway|data <sha>`）。新资产走 `asset_client.py submit` → 管理员在「资产 · 资产入库」审核 → `ssh 5090-2 r2s sync-assets`（10 分钟定时器也会同步）。**11-06 16:54 起网关 10081 只放行 WireGuard**：`5090-2` 和本机直连会被 reset，脚本调 API 要走 `Aliyun` 上的 `127.0.0.1:10081` 或 SSH 转发（做法见归档 11-06 办公室第三版）。详细规则见 `AGENTS.md`「Data Platform on `5090-2`」。

## 服务器

- **GPU**：`5090-1` … `5090-15` 共 15 台同一内网（`192.168.0.x`）的 8 × RTX 5090。`5090-7`～`14` 是 Slurm 集群（`5090-7/8/9` 即原 `rtx5090-138/162/180`，11-11 清空后加入），只经 Slurm 用；`5090-1`～`6`、`5090-15` 与别人共用、直接跑。每卡最多 4 个仿真进程（每个约 6.5 GB），先看 `nvidia-smi` 再用；停进程按 `/proc/<pid>/cwd` 只停自己运行目录里的。运行目录 `/data/robodojo-runs/<批次>/`。
- **磁盘**：`5090-1/2/5` 的 `/data` 快满（`5090-5` 约 3 GB，仿真自己写的回合视频会涨），大批输出先 `df -h /data`。原始数据可直接写华为 OBS：15 台挂载了 `/obs/Public`、`/obs/Employee`（key 不能删除，只写终版文件）。
- **Slurm 集群**（运维 `scripts/cluster/README.md`，交给运营 agent 的 skill `scripts/cluster/OPS_SKILL.md`，用户和 agent 看 `scripts/cluster/SKILL.md`，看板 <http://123.56.183.38:10100/slurm>，登录后也在 10081「计算平台」）：`5090-7`～`9`、`5090-10`～`14` 共 8 台 64 卡一个卡池（5090-15 11-09 移出）；`5090-10` 是登录兼开发机，用户 `ssh -p 34152 <拼音>@116.63.180.90`，`rdev` 交互（`debug`：每人 4 卡、24 h），`sbatch` / `rjob` 排队（`gpu`：每人同时 32 卡、最多 50 个任务、单任务 7 天）；节点上只有 Slurm 作业，别直接在这 8 台上起进程。镜像 `rimg`（Apptainer），仿真用 `/shared/images/common/sim-base-v1.sif`，nvcc 在 `/shared/opt/cuda-12.8`。
- **平台和共享库**：平台在 `5090-2`；共享资产库 `5090-2:/data/robodojo-assets/Assets` 是长期资产库的同步副本，直接改动会被换回。别的机器没有共享库和 `/data/robodojo-assets/sources`（SimReady / GenieSim 杯子会是断链空壳），运行目录的 `Assets/` 要从共享库按需拷。Slurm 的镜像 `/shared/opt/robodojo/robodojo-assets/sources` 只有 GenieSim 杯子，缺的物体加载失败时 `run_batch` 只是悄悄跳过布局：用到 GenieSim / SimReady 物体的作业要像 `g1d_pick_anything` 那样把补全的 sources 只读绑上去（`~/robodojo-runs/pick-anything-20261111/jobs/robodojo-sim-pa`：补全的文件只放 OBS `assets/pick-anything-sources/`，每个节点第一次在 `/scratch/tmp/$USER/assets/` 拼一份（链接镜像 + OBS 拷贝），按 OBS 上的 `pick-anything-sources.manifest` 逐个核对路径和大小，对不上就让作业失败）。资产不要放 `/shared`（2 TB 大家共用）。
- **环境**：仿真 `/root/miniconda3/envs/RoboDojo`（Isaac Sim 5.1），导出 `robodojo-lerobot`（lerobot 0.4.4），上传 `/data/robodojo-runs/ms-venv`。`dsw-share1/2`（8 × H20）也能跑 Isaac，安装包备份在 NAS（归档 11-03 dsw-share1）。服务器 `/usr/local/bin/ffmpeg` 不带 libx264，新环境要链系统 ffmpeg。

## 进行中（开着的 PR）

都和 `main` 有冲突（至少 `HANDOFF.md`），合并前要先把 `main` 合进来，并把它们的 HANDOFF 段落改写成本文件的格式。

- [PR #181](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/181)：四只灵巧手在深圳实验室抓杯；[PR #187](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/187) 叠在它上面：四只灵巧手的照图搭积木专家。
- [PR #180](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/180)：G1-D 手腕螺丝和光滑黑色塑料外观（会改变所有 G1-D 仿真画面）。

## 待人工处理

- **资产库审核**（「资产 · 资产入库」，批准后 `ssh 5090-2 r2s sync-assets`）：办公室第三版 `20261106-215349-04078f` **批准**，`20261106-163913-797820`、`20261106-152222-a3fcfc` **驳回**；倒豆 Plus 基准布局 `20261106-143704-f50ca4` 批准，否则平台评测找不到 seed 1320–1328 的布局。
- 撤销 `5090-2:/root/.r2s_beansplus.key` 对应的写 key；Sand3D 导入时用户的写 key 曾贴在对话里，在页面轮换。
- 巡检 agent 改用 `scripts/datasets/PATROL.md` v1.5（11-09 起一天一轮，每轮都做实测缺口和元数据补全）；新建数据集组的名称、链接、来源类型等由管理员补。
- 确认 DSW 里 `data-eai`（`/mnt/data`）的高级配置是 `{"mountType":"ossfs","fs.ossfs.args":"-ototal_mem_limit=4294967296, -oreaddirplus=false, -oinode_cache_eviction_threshold=300000"}`（11-09 两次 `ossfs2` OOM 断挂载；容器里看不到它是否生效）。
- 给巡检 agent 加上 `scripts/datasets/QC.md` 的每日一轮（排在巡检之后，和扫描合计 ≤ 3 个 OSS 读进程），并把 `PATROL.md` 新的读进程额度交给它；挂载恢复后 `ds_qc.py next` 会自动重排被中断的 AgiBotWorld-Beta 和 so101。
- 毛巾 `Garment/microfiber_towel/00000` 在平台上点「确认登记」。
- H20 旧质检网页停用：新页面确认无误后，用户自己停 `dsw-share1` 上的 18761 服务、quality-public 和 cloudflared，并处理本地 `/mnt/data_quality_check`。以后流水线结果放 NAS 的 `/mnt/workspace/data_quality_check/`。
- G1-D `arm` 执行器 `effort_limit_sim=100` 要改回 URDF 值（肩肘 25、腕 5 N·m），用户已要求，单独开分支并做 GPU 回放验证，在 CONTRACT 记一笔。

## 剩余事项与风险

- **新旧数据不一致**：办公室房间 11-06 回到照片位置（10-29 到 11-06 采的办公室数据背景是平移后的房间），10-30 办公室灯光调暗；夹爪 10-21 改力、10-23 限速、之后两指联动。用旧数据训练的策略在当前 env 下评估，画面和夹爪行为都有差别。
- **场景实测**：除深圳实验室外没有卷尺；全部没有机器人相机叠图；吧台照片叠图要补拍。下次去现场按 `real2sim/scenes/SKILL.md` 一次采齐。
- **G1-D 移动版**：共享库没有 `g1d_mobile_dex1.urdf` 和移动版布局；录制和导出只认 16 维，采带身体自由度的数据前先改契约；送杯任务布局 0、3 抓杯失败未修。
- **XPolicyLab** 的 `_robot_info.json` 没注册 `g1d*`，用它的 `train.sh` 拿不到动作维度，要给子模块仓库提 PR。
- **真机模型的仿真评测**：Motus eps222 / eps380、EWAM 在量杯倒豆上都是 0 成功，原因没拆开；桌高 0.775–0.865 m 待实测。
- **资产库**（`BanzhiFlywheelWeb/asset_store.py`）：`check()` 平方级，一次改上千个物体会超过网关 120 s 报 502，但提交其实已存下，先查 `GET /api/assets/submissions` 再决定是否重提；SimReady 的「没有 USD」警告是误报。
- **柔性物体**：抽出或抬起夹片会把布带走，接折叠 / 擦桌任务时要处理释放；材料没做实物标定。
- **刚体豆物理 11-10 改了**：`g1d_beans_rigid_sim` 从 8 改 32 个 GPU 约束分区，之前的刚体豆数据和评测都是 8 分区；`mug/00005`、`mug/00012` 仍会有豆子卡进杯壁；杯子剖面在内收 / 偏心杯上有误差，`feasibility.json` 的漏豆排除要重评。
- **共享库倒豆布局**：`g1d`、`g1d_counter`、`g1d_lab` 的旧倒水 / 杯对杯布局是 4 mm 豆子参数，和当前 `build_asset.py`（5.6 mm）不一致。
- **Newton 后端抓取不稳**：MuJoCo-Warp 没有 noslip，捏半圆柱积木会被挤出；分拣专家布局 0 成功，布局 1、2 各丢一块，布局 2 还出现过一次求解发散（零四元数；评估客户端现在把这种回合记成 unstable 并结束，CPU 测试覆盖，Newton 上未复现验证）。用 Newton 采数据或评测前先看 `env/backends/README.md`「isaaclab_newton」末段。
- **可能残留的占卡进程**（来自旧记录，用前确认）：`5090-6` tmux `motus380-8111`。
- 精简前的完整状态、风险和下一会话清单在 `docs/history/handoff/status-snapshot-2026-11-08.md`，其中仍可能有没搬过来的长尾条目。

## 下一会话

1. 读本文件、`git log origin/main`、相关 SKILL 和 `scripts/datagen/CONTRACT.md`，从最新 `origin/main` 开 worktree 短分支。
2. 倒豆子 Plus：`g1d_pour_beans_plus_v2_505` 已发布（OSS tar、ModelScope、OBS、质检视频）；剩 `dsw-1` 恢复后提交混合热启动训练（`docs/beans-plus-v2-release-and-finetune.md` B 节），和 `r2s deploy` 后 fork `beans_plus@v2`（同文「登记和平台数据集」）。和 DLC 20kdecay3k 两个作业（`dlc6gim8bnbm0qj4`、`dlc6qi7m38rsznte`）的评测比较。评测原始数据在 `5090-4/5` 的 `/dev/shm`，重启就没了，要留先打包。
3. 积木 / 分拣 9 份数据上传（`scripts/datagen/SKILL.md` 第 8 步），原子任务和新造型补测试基准。
4. 处理「待人工处理」里需要动代码的项（G1-D 手臂力矩）和开着的 PR。
5. 数据清洗：看「数据平台 · 质检」上 `dsw-1` 后台批次的结果，拒绝率异常的数据集复核规则；接着做 AgiBotWorld Alpha 的专用转换器（`QC.md` 第 5 节）。
6. 现场采集（卷尺、ChArUco、机器人相机画面）后跑 `overlay.py` / `acceptance.py`。

## 最近任务

### 2026-11-17 Dex1 five-task retiming and upright rack insertion
- Branch feat/aurora-task-experts-20261116 / draft PR10 implements native physical retiming across 25 scene/task pairs. Office/Shenzhen/Lab cup native task acceptance passed in 728/775/701 controls (1.70x/1.70x/1.92x). No >=2x full success yet. Legacy scale-less traces fail the old independent-rate audit, so these receive no full QA credit; trace-bound 2.5x candidates are running. School cup stalled at an actual 82-degree tilt because this adapter had capped roll at 115 degrees; the original expert allows 150 degrees and is now restored with a regression test.
- Shared repairs cover native shoulder ranges, collision-aware phone IK/offset hover and bounded tilted withdrawal, cup local-IK recovery, cap forearm redundancy/body entry/separation, and rack joint-space carry. School cap completed two turns and native release, then its moving bottle neck exceeded a stale world-frame support height by 28 micrometres. Support validation now uses the bottle reference frame with the same original bounds; native revalidation is pending. School rack grasp passed 30 stable controls but loaded rotation slipped at control 912; opt-in post-lift pressure ramp and regression were ported from donor 8c6e25e1. Folder default placement follows each table edge; private candidate stations move Office/Lab/Shenzhen 6 cm back and remain unvalidated for platform registration. Shared entry waypoints from a real School grasp passed 14,072 offline CAD samples on the new reset and are recertified before every reuse. Low Office grasp adds a zero-yaw proposal. Phone support-plane 0.2-degree pre-release prediction is diagnostic; actual final cavity, support contact and released-stability criteria still decide acceptance. School phone needs a candidate initial box shift of +8 cm in Y for a collision-free transfer endpoint; complete native placement is pending.
- Cloth uses commanded body coordinates. Office native second approach passed, then left acquisition failed because only one finite-area layer qualified. An offline 0.5 mm lower left approach admits both independent finite-area contact patches on the recorded geometry; the revised 0.5 mm left/1 mm right planning envelope passes 45 exact command samples with 0.499 mm minimum table clearance. Native acquisition retry and complete second folds remain pending. Both folds retain material-bottom-corner acquisition and contact-qualified native no-slip attachments. Actual CAD table and final task gates stay active.
- Full CPU gate passed 693 tests, 14 skipped and 420 subtests. Fast candidates explicitly use 2 mm wrist roll/yaw planning clearance and 4 mm dynamic TCP lag; Counter rigid tasks use its existing 8 cm clearance station. URDF/native joint bounds apply; acceleration and Dex1 force remain planner/estimated parameters. Frozen source/launches share runs/aurora_bench_20261116/native_source.lock. Current queue is runs/dex1_bench_speed_20261117/queue.json; no new accelerated video published yet.

- **2026-11-17 Aurora grasp/runtime and Dex1 gallery** (`feat/aurora-task-experts-20261116`, draft PR10): distinguish measured loaded jaws from inward motor force targets, retain actual sensor clearance, and split coarse full-body/fine sensor sweeps. Physical speed candidate is user-requested 2x with native URDF limits and 30 fps recording; future attempts execute frozen source. Three repaired folder retries queued on GPUs0–3.
  Aurora towel modules, native particle recording and masked force/constraint-reaction observations are implemented across five scene configurations; native cloth validation remains pending. Full CPU gate passed 635 tests, 14 skipped, 420 subtests. Formal accepted count remains 0/25.
  Dex1_1 five-scene full twofold videos are live in Bench through Web9823277 / merged PR15. All five execute through release but fail final 30 mm material error, honestly shown as failed. Real live-gateway Chrome verified all five full video tails and mobile layout. Next entry points are runs/aurora_bench_20261116/grasp_fix_queue.json and cloth_expert.py native smoke validation.

- **2026-11-16 Aurora complete-task repair** (`feat/aurora-task-experts-20261116`): short clips are native early failures, not completed demonstrations. Counter screw failed at a fixed 100 mm pregrasp before its certified cap search; posture-constrained entry now uses that full search directly. Counter folder had 0.74-degree pregrasp tilt and unilateral contact; The temporary 0.3 mm / 0.15-degree IK filter caused zero-motion planning failures and has been reverted to the original 2 mm / 2-degree entry tolerances; native sensor collision checks remain.
  Adaptive sweep sampling proves distant assigned sensors stay separated before using the source margin; near contacts retain 0.1 mm sampling and carried pairs use twice the displacement bound. Recorded phone segment passed both old/new full checks, 1264 versus 65 samples, 61.97 versus 3.21 seconds. Full CPU gate passed 629 tests, 14 skipped and 420 subtests plus Web UI checks. Exact-pose transform caching avoids rebuilding stationary convex bodies, with identical verdicts on 30 recorded moving states. Native counter repairs and full task completions remain pending; original productive runs retained.


### 2026-11-16 direct video gallery and four-GPU execution
- User now authorizes GPUs0–3. Native queue/launcher and all five collection registrations updated; four cards have active native jobs. Aurora gallery deployed via merged school-web PR11/12, Web3eba524, direct player with25 task/scene choices and optional synchronized tactile views.
- qc_lerobot collection failure came from upstream Web tests being selected for the school-web submodule. check.sh now runs the configured school branch's own full test suite; upstream split/asset tests remain selected for other branches. Optional QC import moved into its own test usage. Restored three missing robot asset dependencies in the private validation overlay.
- Corrected legacy geometry-fixture fallback after full-suite coverage. Full gate627 passed,14 skipped,420 subtests passed plus JS UI checks. Chrome test selected25 combinations, played native video and decoded four tactile streams; production gateway verification pending final receipt.

### 2026-11-16 native startup compatibility repair
- v13 rejected the native self-collision guard's valid zero-margin geometry. Permit exact zero margin and add a constructor regression. Preserve all v13 attempts, retry fifteen scene candidates with v14 IDs.
- Phone guard initialization and recorder finalization now always produce failure receipts, preventing an unhandled startup error from leaving postprocessing waiting for an outcome.
- Focused121 tests plus379 subtests passed. Native v14 recheck queued on GPUs1–3 using measured free memory and at most4 compute processes per card; GPU0 excluded. Existing jobs preserved. Full gate still has qc_lerobot collection failures.

### 2026-11-16 Aurora grasp clearance and Bench video completion
- Diagnosed common pre-contact failures from native terminal geometry. Assigned sensor-object pairs use 0.1mm halfspace margin; phone/folder/screw Aurora motor lead is capped at 0.1mm and closing duration accounts for physical stroke. Other pairs retain source margins and solid intersections remain forbidden. Sweep sampling uses the smallest active margin. Native recheck pending.
- Repaired source-task budget metadata and generic publication round binding. Published folder341/screw365-frame failed attempts, three native cameras plus four simulated tactile streams each. Native contact audits show no unintended pairs; H5 independent readback passed. Gateway49 media Range206/ftyp checks passed; browser UI verification blocked by disabled local browser control.
- Focused121 tests plus379 subtests passed. Full gate lint/format passes, still two existing qc_lerobot import collection errors. Five Aurora collection requests exported after platform API update, including recovered folder and actual articulated bottle bindings.
- Fifteen phone/folder/screw scene candidates queued by queue_grasp_fixes.py on GPUs1–3 with automatic video/tactile postprocessing. Current foreign jobs leave~3.2GiB per GPU; GPU0 excluded. Aurora towel runtime/dynamic-cloth tactile and remaining cup fixes still pending; formal accepted0/25.

### 2026-11-16 Aurora source prior native validation
- Folder candidate startup uses root Y -1.03m and waist 0.4rad relative to office, translated with each scene; near-endpoint IK refits retain original bounds and 2mm/2deg checks. Offline endpoint cleared, complete native entry remains unresolved.
- Office phone v11 uses 27mm grasp height and 2mm planner padding; school/counter v12 launched on GPUs1/2. Office screw v4 and folder posture v3 are live. GPU0 excluded. Formal accepted count remains zero.
- Focused checks80 passed plus379 subtests after materializing75 exact-hash LFS meshes. Registration test now binds actual URDF path and SHA. Full scripts/check.sh lint/format passed, collection still blocked by two existing missing qc_lerobot imports.
- Runner now snapshots folder grasp_prior.json; v3 effective prior separately preserved. Continue native grasp verification, other-scene rigid adapters and Aurora towel/soft-surface tactile port.

### 2026-11-16 reuse Dex1 task experts for Aurora V7
- Reused original folder and screw controllers, priors, stage criteria and replay auditors; source geometry, TCP, jaw axis, physical opening and assigned gel contacts bind to the actual registered body. Added shared native source-task executor and independent bottle/cap tactile poses.
- Folder/screw retain source 300Hz physics and 30Hz control. Folder native trial initialized but no certified IK entry was found; screw native reached pre-grasp commands. Five-scene object layouts restored with source hashes, preserving updated rooms. Aurora towel remains a separate runtime port.
- Native phone scans reject 3mm expanded sensor clearance, admit 2mm; exact cradle scans require a 27mm TCP height above phone bottom. Original 18/23mm settings fail. Three executed approach priors recovered; each reuse recertifies model/scene identity and full motor path.
- Focused CPU gate118 passed. Active source runs and raw outcomes under runs/aurora_bench_20261116/cases; full gate still expected to encounter existing missing qc_lerobot imports. GPU0 excluded; no complete native task success added yet.


### 2026-11-16 recovered-school floor support and five-scene phone validation
- Reconstructed the first-step school rejection: only the two wheel support margins failed; actual solid overlap was false. Recognize the updated registered room real_scene4_preview_recovered floor under the existing school identity.
- Reused existing wheel support clearance for this exact floor; regression proof rejects foreign rooms and tables. Focused tests69 passed; full gate retains two missing qc_lerobot collection errors.
- Active phone trials office/counter v7 and school/Shenzhen/Shanghai v8 cover all five scenes on GPU1-3; offline tactile, rendering and publication finalizers started. Other three task adapters pending.
- V7 shared asset library release2, repository LFS meshes uploaded and PR10 head51830ffd. Six prior native Bench videos verified through Range HTTP206 and MP4 headers; current candidate model hashes agree.


### 2026-11-16 V7 repository and shared platform publication
- V7 full URDF, camera/adapter visual and collision meshes, model contract and source audits added to real2sim/robot; platform embodiment registration and native full-body preview updated.
- Asset submission 20261116-140855-7d3811 approved as library release 2; official shared mirror sync completed and all 384 model files SHA256-verified, receipt runs/aurora_bench_20261116/v7_shared_asset_verified.json.
- Bench has all five V7 cup-scene videos plus office phone failure, all four-channel tactile. Current repository model version and per-episode frozen URDF hashes agree.
- Phone approach 7.45 mm error traced to 0.05 rad dispatcher margin clipping a 0.025 rad planner endpoint; align planner with dispatch bounds. New office/school/counter native phone trials on GPU3/1/2; remaining three task adapters pending. Focused tests 66 passed.


### 2026-11-16 Aurora V7 phone adapter
- Branch feat/aurora-task-experts-20261116, PR10 draft. Added Aurora TCP/jaw/contact adaptation to the original phone expert and exact Cube tactile geometry.
- Preserved fixed-base 16-motor dispatch, auxiliary targets recorded only when commanded. Focused CPU gate 66 passed; full gate has two existing missing qc_lerobot collection errors.
- V7 office cup native success 1263 controls, packaged; school slipped at 2240, counter left trajectory failed at 797. School/counter failure rendering underway.
- Active native runs aurora_office_v7_phone_v6 (GPU3), aurora_g1d_lab_v7_camera_up_cup_v4 (GPU1), aurora_g1d_shenzhen_lab_v7_camera_up_cup_v4 (GPU2). GPU0 excluded; unscrew/folder/Aurora towel executors pending.


### 2026-11-16 Aurora V7 flange/camera reconstruction
- User confirmed V7; 152 recovered source files verified. Generated CAD-seated full body, 75 mm mount, 180-degree camera-up indexing and four simulated tactile channels.
- Camera-down office trial stopped at 408 controls with bracket/table contact at 0.715 m; prior servo-bias interpretation was corrected and feedback change removed. Native FK agrees within 0.2 micrometres.
- CPU tests 57 passed, 20 camera-up startup checks passed. Full check lint/format passed; collection remains blocked by two pre-existing missing qc_lerobot imports. Office camera-up V3 is running; five-task/five-scene formal accepted count remains zero.
- Entry point scripts/g1d/xense_gripper/build_v7_mount.py; assets and logs in local-cache/aurora_bench_20261116. Optical/dynamics calibration and remaining experts pending.

### 2026-11-16 Aurora 原生任务与触觉接入
- 分支 `feat/aurora-task-experts-20261116` / 草稿PR10。办公室1590帧、上海1558帧、深圳1578帧通过原生倒豆判据；诊断预算80秒、原任务20秒，正式验收0。办公室成功触发时杯倾27.8deg（原判据30deg）。
- 学校与柜台继续适配。学校V3/柜台V2分别被新增2mm跟踪门限拦截，已让持物阶段复用原专家10mm收敛口径；学校V4、柜台V3原生重跑，原生持物与碰撞判据继续执行。柜台后退站位y=-.88、腰.3rad/pitch20deg；学校腰.25rad/pitch10deg。
- 四胶垫力/摩擦力、FEM、三路RGB及明确帧索引已接通。办公室1590帧HDF5独立回读通过，7路视频已发布；终态重复RGB捕获已修复并加回归。已完成触觉包13.6GB逐文件哈希校验后转同机本地盘，原路径用链接访问。
- 51项针对性CPU测试通过；完整check的lint/format通过，收集阶段仍有固定Web缺失qc_lerobot的两处既有导入错误。手机监测已适配真实双胶垫身份、实测开口与源TCP，手机专家、文件夹、拧瓶盖及毛巾专家待完成。所有场景expert/train，GPU0排除，登记模型安装/TCP与触觉光学标定待补。

### 2026-11-15 学校独立远端恢复
- 新建独立私有仓库 `yky666/BanzhiFlywheel-SYSU`，不依赖原 fork 网络；保留备份中的主仓历史与许可证。
- 仿真主仓使用 main，学校 Web 源码保存为 school-web 分支，Web 子模块 URL 与提交改为同一独立仓库。
- 服务器运行服务与业务状态不随远端恢复更新；迁移环境和成员隔离说明见 docs/migration-21197-20261112.md。
- 恢复验证、LFS 可用范围和缺口记录于运维恢复报告，历史内容未宣称超出本地备份范围。
- 
- **2026-11-14 三手真实试跑与共卡授权**：7 个真实回合均完成1530帧但任务失败，14段视频保留；另1个USD缓存引用失败。修复 measured 灵巧手状态误记目标值，私有 USD 缓存按回合隔离；9项回归通过。用户明确允许GPU0单路共用，起跑需11GB空闲、低于4GB仅停止自己的作业；独占队列不变。旧7轮手状态语义不合格，不计标准QA；入口 shared_gpu_once.py。

- **2026-11-14 三手 30 Hz CPU admission**（`roborsr/dex30`）：排 GPU 前运行真实策略导入、1530 步动作生成、两种维度及成功/失败 HDF5→视频样例；源码/15 组配置与布局哈希绑定检查凭据，改动后拒绝陈旧凭据。8 个针对性测试通过；样例不发布、不计物理成功。全仓门控仍缺 `qc_lerobot`。15 个作业恢复等待空卡。

- **2026-11-13 RoboRSR 三手型 30Hz 试验**（roborsr/dex30）：复用学校登记的三款本体，准备60组合，15组双杯倒豆可执行，45组缺任务/专家/私有道具待恢复。
  使用头部双目、54/58维绝对关节动作，记录原始时间戳，保留失败回放；标准QA需接触审计、原生重放及官方导出审计。运行根目录 runs/roborsr-dex30-20261113。
  记录/视频回归2项通过，task inventory检查通过。全仓check.sh已执行，迁移源缺qc_lerobot导致收集失败（Inspire测试已补回只读资产引用），日志在运行根目录。
  GPU必须空闲且取得租约才启动；15个真实单回合队列已启动等待，当前未有新物理成功。部署重启导致发布扫描失败后会自动重试，记录/发布恢复测试3项通过。平台进度使用r2s publish发布，/roborsr公开只读。

- **2026-11-11/12 按名字拿任意物体 `g1d_pick_anything_5056` 发布**（`chongzheng/datagen-pick-anything`，[PR #241](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/241)）：任务、物体池（共享库有三级名字的可抓物体 551 件、44 大类，`scripts/objects/pick_anything_pool.json`）、布局（目标 + 3–5 件干扰物，约一半含同大类；布局 i 的目标是固定洗牌的第 i mod 551 件）、专家 v2（`pick_anything_actions`：顶部抓到物体顶下 1.2 cm、慢下降，目标离开中线）、验收 `pick_anything_v1`（最后 30 帧目标抬高 ≥8 cm，干扰物水平 <3 cm、竖直 <2 cm）。16 个候选 folder（720–735，各 551 布局、target 313）在 Slurm 11 路 + `5090-2` 5 路采集，6074 次尝试 5063 合格；导出 5056 条 / 1165481 帧、3642 种指令，464 件物体当过目标（44 大类全覆盖），87 件抓不起来（宽 / 高的积木和瓶子）。
  发布：ModelScope 私有 `ChongZheng/g1d_pick_anything_5056` revision `56d5c0a6…`（253 文件逐个核对，匿名 404），OBS `datasets/g1d_pick_anything_5056/` 和 `_qc_eval_result/`（15168 个 mp4 已 `r2s publish`，round `g1d_pick_anything-r1`）；registry 条目 `released`。新增 `export.py --shards/--workers`（分片并行转换后 `aggregate_datasets` 合并；转换器编码队列不设上限，内存随分片长度涨：48 片 × 105 条在 384 GB OOM，160 片 × 32 条、40 并发峰值约 360 GB，79 min）。
  坑：Slurm 资产镜像缺 254 件 GenieSim 和 2 件 SimReady 的 sources，前 2 小时集群路只能采到池里其余物体（布局大多被跳过）；补全的 2.2 GB sources 放 OBS `assets/pick-anything-sources/`，`robodojo-sim-pa` 同步到节点 `/scratch` 后只读绑上续跑，修复前用到缺失物体的 7 条已移到各路的 `_missing_assets/`、不进发布。`5090-2` 上 3 个 worker 卡死 6–8 小时（`finishing` 不结束），按 pid 停掉。
  验证：`export.py` 逐帧读回 5056/5056，`audit.py` 重算验收 5056/5056、布局不重复（validated）；`test_datagen.py` export / pick_anything、ruff、CI `check.sh` 通过；没做开环回放抽查。#241 合并后 `r2s deploy bdc70fa`，平台 `pick_anything@v1`（草稿）parts 已改为 `g1d_pick_anything_5056`，页面读到 5056 条 / 1165481 帧、5056 个质检回合。遗留：需要时发布 `pick_anything@v1`，开环回放抽查几条；16 路原始数据（合格 HDF5 + 全部 sidecar，225 GB）在 OBS `raw/pick-anything-20261111/`；Slurm `/shared/tmp/chongzheng/pick-anything-20261111/`（264 GB）11-12 核对 OBS 副本后已删（原始数据 11 路逐路比对文件列表和大小一致，数据集 37 GB 和质检视频在 OBS `datasets/`）。
- **2026-11-11 可切换仿真后端**（`fredrichie/env-sim-backends`）：`env/sim_backend.py` 选后端（`--sim-backend` > `ROBODOJO_SIM_BACKEND` > sim 配置 `backend:` > `isaacsim`），任务、布局、判据、评估客户端各后端共用。新增 `mujoco`（`env/backends/mujoco/`，MuJoCo 4.0，CPU、`mujoco.Renderer`，G1-D 参数抽到 `g1d_spec.py`）和 `isaaclab_newton`（IsaacLab 3 + Newton：`env/backends/newton/physics.py` 负责复制/重建模型、PhysX 视图替身、雅可比、接触属性、关节限速，`isaaclab_compat.py` 处理 xyzw 四元数，`g1d._repair_imported_usd` 把碰撞 API 移到网格上，tiled capture 自己驱动 RTX）。
  验证：`check.sh` 357 passed（含 `env/backends/mujoco` 9 个，端到端分拣）；`5090-2:/data/robodojo-runs/sim-backends-20261110/`：IsaacLab 2 回归布局 0/1/2 全成功；Newton 布局 0 成功、1/2 各 3/4，头部和手腕 RTX 画面正常，雅可比和有限差分一致。
  非 isaacsim 后端求解发散的回合记 unstable（`EvalEnv._end_diverged_envs`）。
  遗留：Newton 抓取不稳（见「剩余事项」）；Newton 不支持柔性/颗粒/流体和 Isaac 铰接物体，MuJoCo 只支持 G1-D 刚体任务；`g1_d_jiuhuashan` 在 MuJoCo 后端没有模型。

### 物体分支整合验证（2026-11-11）

- 四条 5090-2 分支已整合；名称表保持主线当前格式。完整 CPU 检查 358 passed、6 skipped、82 subtests；三个新增生成器的原登记/照片校验和裁纸刀登记版本一致性通过，六张新增 LFS 照片按 SHA256 核验。原分支中的物理、外观缺口仍有效；本次未做 GPU 验证、共享库安装、平台发布或部署。

### 服务器物体源码整合：liuxiaofan/objects-paper-knife-refresh

- 来源：`47fee43704d9aef6e7678dd5094985593eb5db31`。保留主线名称表的三档名称与 category；以下为源分支历史记录，本次不重跑 GPU、不发布资产。

### 裁纸刀封面修正（2026-10-30）

- 卡片误选按字母排序靠前的clamp_lift.png，蓝块为夹持代理，不属于资产。发布无夹块的00_model.png作为首张图；夹持证据保留。check_paper_knife.py同步输出该封面名。验证图片内容与干净sim.png完全相同，并检查平台扫描首张路径；不涉及模型/物理参数改动。

### 裁纸刀当前登记复核（2026-10-30，liuxiaofan/objects-paper-knife-refresh）

- 独立目录 `/data/robodojo-runs/paper-knife-20261030-review`，从origin/main开始；当前确认版本 `62175d66efdd88d43d98ec535b3bbf90265cc0ed33c45e00009ecfa32f012fdc`，登记人刘小凡。数据库重算、四张原图哈希一致，尺寸/质量/泛化要求不变。更新生成器来源与版本，按当前登记重新生成、复核；历史失败及代理测试记录保留。
- 本次重新生成后名称apply/check通过；标准落地四件OK；validation01原生工厂、通道、阻挡、夹持代理及复位通过；仓库检查91 passed、1 skipped、82 subtests passed。仍缺背/底照片及机器人场景抓取证据，保持研究资产、未装共享库。结果见资产REPORT.md和delivery_report.json。

### 服务器物体源码整合：yangkaiyuan/objects-wooden-arch

- 来源：`9528b292af1ab5b60997e55278abcfe52452a581`。保留主线名称表的三档名称与 category；以下为源分支历史记录，本次不重跑 GPU、不发布资产。

#### 2026-10-29 木质拱形积木实测重建（杨开元）

分支yangkaiyuan/objects-wooden-arch。用户确认60.10×29.72×30.04mm、拱顶厚9.58mm，
修正旧“未实测”说明，v3重确认 `ff33fb65e47df98cac53a62e1c55494a3c78ab537595ae5c8748367a95bc6e75`；质量24.6g。
独立专用生成入口make_wooden_arch_block.py，不提交其他会话未跟踪的多物体脚本。
圆拱孔贯通、分片凸碰撞、可见面实拍木纹，未知面纯色。CPU项目工厂质量/惯量、
落地、通孔/实体阻挡、独立复载、夹块抬升/滑移、非零运动复位通过；GPU标准落地通过。
GPU目标setter未实现，v2失败/v3接口失败均保留；CPU夹块50mm抬升滑移约0.024mm，非机器人抓取认证。
SHA `da4d03d9040db62ceb24b1f4fecdeb830c2a504ab6ec6c6d6f4658054d8ee6c0`；缺面、外缘细节、真实材料/摩擦/机器人夹持未验，研究候选，未替换共享旧模型。
报告/所有名称/复现入口：real2sim/objects/Rigid/wooden_arch_block/00000/REPORT.md。
下一步补背面/右端/底面及内拱照片，人工外观复核与真实夹持标定；授权后才能部署共享库。

候选已定向发布平台研究区wooden_arch_block_measured并关联原资产；旧模型/preview/check和镜像SHA全部不变，确认输入仍有效。源码保存本地独立分支，GitHub认证缺失，未推送/PR/合并。最终全仓91 passed、1 skipped、82 subtests passed。

### 服务器物体源码整合：yangkaiyuan/objects-wave-curve-cup

- 来源：`1f0efdd00901a75152c53e31750eaa595e0ff5fd`。保留主线名称表的三档名称与 category；以下为源分支历史记录，本次不重跑 GPU、不发布资产。

#### 2026-10-29 波浪纹杯子00000与三变体（杨开元）

独立分支yangkaiyuan/objects-wave-curve-cup；real-object-v3 4245652b登记与照片SHA开工时重验有效。
外口72.76/底60.61/高93.01mm网格同值，实测110.9g。开放圆口、模压横槽、圆润卷边；
局部壁厚2/底厚3/槽深0.55mm及颜色粗糙度为照片假设。蓝陶瓷、红硅胶外观、银铝三变体
只改允许的颜色/材质，外壳相同，变体质量为密度估计。全族实际工厂落地、质量、
双实例、杯口留物/侧壁底壁阻挡、自由杯留物、推块阻挡、非零运动后复位和复静置通过，
check_object 4/4通过。缺背面/底面，外观待审核，真实摩擦/材料/机器人夹持未验；未装共享库。
全仓90 passed、1 skipped、82 subtests passed（先LFS缺文件失败，checkout后通过）。
原生报告、全部名称、SHA、复现入口：real2sim/objects/Rigid/wave_curve_cup/00000/REPORT.md。
生产运行时快照SHA另存preview/runtime_source_sha256.json，未提交其他会话的env改动。
下一步人工复核照片对照；用户授权后只装00000–00003已验证产物，保留备份并刷新平台。

平台四件预览与原生报告已定向同步，确认输入SHA和版本未改，非目标记录未变，保留人工审核。远程HTTPS推送dry-run缺认证（terminal prompts disabled），未推送/PR/合并。

### 服务器物体源码整合：codex/objects-nano-glue

- 来源：`5a03055e832cba388532db54287ebce95f36c91b`。保留主线名称表的三档名称与 category；以下为源分支历史记录，本次不重跑 GPU、不发布资产。

#### 2026-10-30 纳米胶实测研究候选

`Rigid/nano_glue/00000`；登记杨开元，Codex受用户委托建模。用户确认asset_origin=physical_object，版本5f644898fc244b11b83668e12489e60aaff67d35e0745d9b178c9f8f4ba6b939。实测72.50/38.77/29.85mm、91.8g，内孔印字与端面实拍纹理；实际工厂CPU静置、通孔/实体阻挡、夹块代理50mm抬升/2s保持/释放、阴性对照、复位/独立复载通过，GPU标准落地通过；91测试+82子测试通过、1跳过。完整印字方位/内壁遮挡区/底面缺照片，近似相机对照未通过完整外观；非机器人抓取、非材料标定，研究候选，未装共享库。原生报告/全部名称/模型SHA和复现见real2sim/objects/Rigid/nano_glue/00000/REPORT.md。入口make_nano_glue.py、check_nano_glue.py。

### 三端分支补齐（2026-11-11）

- 纳入双端整合分支的九华山 G1-D 标定配置、测试立方体生成器及裁纸刀干净封面；倒豆 Plus v2 工具和发布说明保留主线最新版本。对六条已压缩合并的旧分支逐个核对完整目录树一致后补齐提交关系。验证：完整 CPU 检查 358 passed、6 skipped、82 subtests。原工作目录的未提交改动与产物保留；不运行 GPU、不发布资产或数据、不部署平台。

- **2026-11-11 开源场景库上平台**（`chongzheng/scenes-open-source`，页面 [BanzhiFlywheelWeb#33](https://github.com/Zheng-Chong/BanzhiFlywheelWeb/pull/33) `37602cf`）：场景页新增「开源场景库」，GRScenes-100（CC BY-NC-SA，非商用）和 SceneSmith House + Room（Apache 2.0）。场景本体不放 `5090-2`：解压后在 `dsw-1` NAS `/mnt/workspace/r2s-scene-sources/<lib>/`，原包计划放 OSS `/mnt/data/r2s-scene-sources/<lib>/`；平台只读仓库里的 `real2sim/scene_libraries/<lib>/{library.json,scenes.json}` 和 `r2s publish` 的 `preview/<scene>/`（后端 `scan_library_scenes`，场景 id `<lib>/<scene>`，不进任务选择和孪生审核，删除返回 409）。工具 `scripts/scenes/open_scenes.py`（download / verify / extract / render / catalog）和 `render_library_scene.py`（Isaac 加载、计数、RTX 出 overview / top / room 图；`--gpu N` 用 `CUDA_VISIBLE_DEVICES` + `activeGpu` 单卡，否则 Kit 在共用机的满卡上 OOM）。
  状态（11-11 16:30）：GRScenes 99 个已解压；SceneSmith 252 GB 下完在校验，之后 `dsw-1:ss_after.sh` 自动解压并只把 `mujoco/usd` 传上集群。
  批量渲染在 Slurm（`chongzheng/scenes-open-source-render`）：dsw-1 经 `5090-2`（`/root/.ssh/tmp_slurm_cz`，内网 `chongzheng@192.168.0.24`）rsync 到 `/shared/tmp/chongzheng/open-scenes-20261111/src/`（不计家目录配额，3 天不动会被清；`xfer_cluster.sh`）；`jobs/render.sbatch` 每组 4 卡 array（`jobs/submit.sh grscenes|scenesmith` 生成清单、排在已有渲染后面），结果在 `out/<lib>/<scene>/`。dsw-1 `watch_submit.sh` 等数据传完自动提交，`sync_platform.sh` 每 20 分钟拉回 `<lib>/renders/`、`catalog`、`r2s publish` 预览和 `scenes.json`（`touch stop_sync` 停）。渲染不启动时间轴（不跑 PhysX：GRScenes 千个物体的碰撞烘焙要几分钟），相机没出帧就继续渲染；离最低地板 2 m 以上的薄水平板一律隐藏（GRScenes 的顶板有的在 `Base/other`），地板认 `floor|/ground/`。集群上 GRScenes 每个场景 3–5 分钟，commercial 作业 536 跑着。
  收尾：全部渲染完把 dsw-1 的 `/tmp/cat/<lib>/scenes.json` 提交进仓库（平台现在的是 publish 的），删 `/shared/tmp/chongzheng/open-scenes-20261111` 和 `5090-2:/data/robodojo-runs/open-scenes-20261111`；原包拷到 OSS 还没做。
  验证：`test_server.py` / `test_split.py` 26 passed（新增 `test_scene_libraries`），ruff；本地 server 场景页两库 30 + 210 张卡片；`check.sh` 其余失败（dexhands、early_abort、inspire）是本机没有 `Assets/`，`main` 上一样。
- **2026-11-11 normal 每人同时 32 卡**（`cursor/slurm-normal-gpu-uncap-a47c`，[PR #226](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/226)）：qos `normal` 的 `MaxTRESPerUser` 定为 `gres/gpu=32`，`MaxJobsPerUser=50` 保留；qos `debug` / `rdev` 仍是每人 4 卡。线上已是这个值。`deploy.sh` 的 `install_configs`（`deploy.sh config`）和记账步骤都写成 32 和 4，避免下次部署退回 16。节点范围仍是 8 台 64 卡，这次没改。
  验证：`bash -n scripts/cluster/deploy/deploy.sh`；`python -m pytest -q scripts/cluster/test_cluster.py` 14 passed；`ruff check` 与 `ruff format --check`（`test_cluster.py`）通过；`git diff --check` 通过。未部署、未 SSH。看板 `slurm.html`、登录机 `/shared/skills/robodojo-slurm/SKILL.md` 和阿里云 `slurm_skill.md` 还要按 `OPS_SKILL.md` 同步。
- **2026-11-10/11 倒豆子刚体豆穿杯壁**（`chongzheng/beans-wall-penetration`）：根因是 PhysX GPU 约束分区默认 8，杯子同时接触几百颗豆时接触解不住，豆子被豆堆压着每步挤进 2–4 mm 杯壁 0.4–1 mm，最后从壁或底穿出（杯子静止时也会，不集中在手指处）。CCD、杯 contactOffset、SDF、1/1200 s 步长、64 次迭代、16 分区都不行。`g1d_beans_rigid_sim.yml` 改 32 分区（最大值），慢约 1.1–1.2 倍；倾倒探针（`rigid_bean_probe.py --partitions`）出豆角度 8 / 32 一样、和真机一致。32 分区豆堆更硬，浅杯会整块滑出、飞过 B 杯远端杯沿，专家改成按涌出量最多回收 4 倍速率、杯口降到最低（`PLUS_SURGE_BACK`）。插件 `g1d_pour_beans_plus` 加 `escapes` / `leaks`（豆子从杯口、杯壁、杯底离开的计数，不参与验收）。
  验证（`5090-2:/data/robodojo-runs/bean-wall-20261110/`，seed 9100 布局）：69 个布局成对比较，8 分区旧专家 → 32 分区新专家：合格 28 → 35，源杯穿壁 / 底 179 → 84 颗（有穿出的布局 24 → 13），杯外豆 4727 → 3190；4 个穿模最重的布局 71 → 6。剩下的穿出集中在 `mug/00005`、`mug/00012`（convexDecomposition，豆子停在剖面外 1–2 mm 不动，像是卡进分解凸包之间）。`g1d_pour_beans_plus_v2` 插件 8 个布局：合格 4 → 5，源杯穿出 18 → 0；但 38、48、53 这三个浅杯雪崩布局在 v2 下仍洒 15–24 颗（8 分区时都合格）。本机 `check.sh`（按 CI 装四手资产）353 passed。
  遗留：已有刚体豆数据（倒豆子 Plus 各份含 `v2_505`、倒半杯刚体）是 8 分区，CONTRACT 已记；B 杯「漏豆」里有一部分是剖面误差（酒杯 `simready_dishware_glass_wine_a01` 的内收、`mug/00013` 偏心腔），`feasibility.json` 排除的 28 只杯子混着这类误判，值得重评；专家 v4 已登记，下批采集用它。
- **2026-11-11 5090-7/8/9 清空后加入 Slurm**（`chongzheng/cluster-add-7-8-9`）：用户确认各人已备份、任务可停。三台（`ecs-5090-40-0005/0003/0004`）停掉 Slurm 外的全部进程和服务（tmux、nohup 守护、supervisor、xshshuo 的 fastego/egoviz 网页服务、wuruihan 的占卡脚本、Cursor/Codex 服务端、docker、tailscale、mihomo、5090-9 的 NFS 导出），root `authorized_keys` 换成和 5090-11 一样的 2 把（旧的留 `authorized_keys.bak-20261111`），删掉本地用户 yuxi/jun/maliang/sarah 和系统盘上的个人目录（`/root`、`/home/work` 等，系统盘降到 11–15%），数据盘 `wipefs` 后由 `node_setup.sh` 格式化为 `/scratch`；操作记录在各机 `/var/log/robodojo-node-reset-20261111.log`，`/etc/fstab.bak-20261111`。7、8 卸载后盘仍被占（挂到已停 NFS 的 hard 挂载、系统服务的挂载命名空间），重启解决。`/boot`（488 MB）满导致 dpkg 卡住：7 卸了内核 152、补 186 的 initrd；9 卸了 157/186/190/191、给 198 编了 nvidia DKMS（GRUB 默认 198，原来没有它的驱动，重启会丢 GPU）。9 的 GPU 4/5 一直 100%/0 MiB（11-04 起有 Xid 31/109），停华为云监控 `telescope` 后 `nvidia-smi -r` 复位成功。
  仓库：三个部署脚本的 `NODES` 加上 5090-7/8/9（`obs_setup.sh` 从 MOUNT_ONLY 移入），修了 `deploy.sh` 两个让重跑失败的问题（Vulkan 绑定循环在已配置时返回 1；ControlPersist 300 s 在长步骤后过期、新连接被公网防爆破掐断，改 3600），`node_setup.sh` 的 apt 等锁 900 s（主机安全 agent 会自己跑 apt 升级）；README 加「加节点」一行，SKILL / OPS_SKILL / 看板指南 / AGENTS 改成 8 台 64 卡。已部署：`deploy.sh` 全量（slurmctld、各 slurmd 重启，运行中作业不受影响）、`obs_setup.sh 5090-7 5090-8 5090-9`、`deploy.sh tools`、阿里云 `slurm.html` / `slurm_skill.md`（md5 一致）。阿里云看板 11:03 被别的会话用 nohup 手动起了一份，systemd 服务从那时起一直 `Address already in use` 重启（1538 次）；已结束手动进程交回 systemd。
  验证：`sinfo` 8 台 `gpu:rtx5090:8`；三台和 5090-11 对照 vulkaninfo 各 8 张 RTX 5090、`/scratch` 2 T、`/shared`、OBS 挂载参数（gid 19999、缓存在 `/scratch/rclone-cache`）、`DenyGroups rjob` 一致；demo 作业 495（5090-8，1 卡）GPU / 驱动 580 / Vulkan / `sim-base-v1.sif` 里 torch CUDA / `/obs` 通过；chongzheng 的 Isaac 采集 `451_*` 在 5090-8、9 上跑出批次（`451_2` 的失败是 `run_batch.py` 槽位 `KeyError: (0, 2)`，与节点无关）。5090-7 的 8 卡被 wuruihan 的 pilot 作业占着（脚本在 sleep 等任务），demo 作业 497 排在那里，跑完日志在 `5090-10:/shared/home/demo/t/n789/`。`test_cluster.py`、ruff、`bash -n`、`git diff --check`。
- **2026-11-10 倒豆子 Plus v2 发布**（`chongzheng/datagen-beans-plus-v2-release`）：第二批 13:44 采满（r3，配方 10 个 folder 各达 target），`g1d_pour_beans_plus_v2_505` 登记为 `released`：505 条 / 384962 帧，audit 重算 `plus_v2` 505/505、布局不重复；OSS tar 16877486080 B（sha256 `f5004c5a…`，读回一致，dsw-share1 写），ModelScope `ChongZheng/g1d_pour_beans_plus_v2_505` revision `47396aea…`（99 文件逐个核对），OBS `datasets/g1d_pour_beans_plus_v2_505/` 和 `_qc_eval_result/`；质检视频 1515 个 mp4 已 `r2s publish` 到 `eval_result`。轮次 `real2sim/collections/g1d_pour_beans_plus-r3/` 写了 `result.json`（OBS 质检单计 1220 次尝试 575 合格）。
  修了两处：`export.py` 把 LeRobot 流式编码器的队列改成不限长（16 核 Slurm 作业 306 上 AV1 跟不上，0.1 s 满队列就丢帧，363 处丢帧到最后读回才报 `FrameTimestampError`；32 核重导 346 零丢帧，1 h 38 min）；`pull_dataset.py` 的 sha256 不再用 Python 3.11 才有的 `hashlib.file_digest`（DSW 是 3.10）。
  `~/bp-r1/` 已由存储清理会话打包到 OBS 后删除（见下一段），导出 venv 的基础 python 随之没了：venv 改指 Isaac 镜像里的 `/root/miniconda3/envs/RoboDojo`（`pyvenv.cfg.bak-1110` 是原配置），审计和质检视频在镜像里跑（`~/bp-v2/jobs/release_tail.sbatch`，要 `-B /obs`）。
  遗留：`dsw-1`（`123.56.183.38:10000`）19:50 起 ssh 握手被关，DLC 训练还没提交；`dsw-share1` 的实例角色没有这个 DLC 工作区的权限（`GetJob` 被 RAM 拒绝），只能等 `dsw-1` 恢复后按 `docs/beans-plus-v2-release-and-finetune.md` B 节提交（tar 已在 OSS，`--dataset` 两个 tar）。平台 `beans_plus@v2` 要等本 PR 合并、`r2s deploy` 后 fork。
- **2026-11-10 Slurm 集群存储限额和自动清理**（`chongzheng/cluster-storage-gc`，页面 [BanzhiFlywheelWeb#28](https://github.com/Zheng-Chong/BanzhiFlywheelWeb/pull/28) `d5001b4`、[#29](https://github.com/Zheng-Chong/BanzhiFlywheelWeb/pull/29) `6b4e655`，已 `split.sh gateway 6b4e655`；限额调整见 [#30](https://github.com/Zheng-Chong/BanzhiFlywheelWeb/pull/30) `e89f925`；顶部限额卡片改版见 [#31](https://github.com/Zheng-Chong/BanzhiFlywheelWeb/pull/31) `12a1042`（三格规则、超过软限的人单独成行带用量条和暂停倒计时、其余收成标签），均已 `split.sh gateway`；[#32](https://github.com/Zheng-Chong/BanzhiFlywheelWeb/pull/32) `69d3d04` 去掉了镜像表下面重复的「存储」表）：新 `scripts/cluster/node/robodojo-storage`，5 台每小时跑一次（`robodojo-storage.timer`）。清理规则：新的 `/shared/tmp/<用户>` 3 天（11-10 17:2x 从 7 天改，当时里面没有文件）、`/scratch/tmp` 7 天没改动就删（改动 = mtime 和 ctime 较晚者；`/scratch/tmp` 跳过在该节点有进程的用户）；Docker 缓存 30 天、节点镜像副本 14 天没用就删（`rimg` 每次使用会刷新 `.<镜像>.lock`）。配额：家目录 + `/shared/images/<用户>` 软限 100 GB（超过后每次提交 `sbatch`/`rjob` 都打印警告，3 天内不降下来就暂停提交）、硬限 200 GB（立即暂停），统计写 5090-10 `/etc/slurm/storage_quota`（每行 `<uid> block|warn <说明>`），由 `job_submit.lua` 和网关执行，运行中的作业照常；单人放宽写 5090-10 `/etc/robodojo-cluster/quota.json`（不在仓库，现为 `{"wuruihan": [100, 800]}`）。用量写 `/shared/usage.{json,txt}`，网关 `/gw/v1/admin/storage` → 面板 `/slurm/storage` → 10081 `/api/compute/storage`；Slurm 页顶部的限额卡片列出每人用量；#29 在作业列表下加了和 DLC 页一样的「按提交人统计」（运行中 / 排队中 GPU）。没用内核配额（ext4 开 quota 要卸载 `/scratch`）。
  验证：`test_cluster.py` 13 passed（新增过期、镜像、配额三项）、ruff；5 台 `--dry-run`，只看 mtime 时 5090-12 会误删 22 万个前一天刚解包的文件（65 GB），改成看 ctime 后 0 个；上线后 demo 临时限额 1/2 GB：`sbatch` 报出原因被拒、网关返回 403，恢复后作业 347、348 正常提交；改成 100/200/3 天后 chongzheng 的 `sbatch`（作业 349）和网关提交（350）都带警告，demo 1/2 GB 仍被拒；阿里云面板三文件、5090-10 skill 的 md5 和仓库一致；10081 页面登录后效果没看（没有账号）。
  11-10 17:3x：Isaac 镜像改为公共：`robodojo-isaac-v2.sif` 移到 `/shared/images/common/`（root 644），原路径 `/shared/images/chongzheng/robodojo-isaac-v2.sif` 留软链接，`bp-r1/sim.sh` 等旧脚本照常；网关镜像列表跳过软链接。v1 已删（v2 = v1 + ffmpeg，SIF 自包含，运行不需要 v1），各节点的 v1 本地副本也删了，v2 本地副本改名到新路径的哈希，不会重新拷贝。v2 备份在 OBS `Employee/chongzheng/images/robodojo-isaac-v2.sif`（下载回来 md5 `4ca95334…` 一致）；`robodojo-isaac-base-v1.sif`（0.1 GB）只在重建时用，留在 chongzheng 名下。`bp-r1/` 里 OBS 上没有的部分已打包为 `Employee/chongzheng/raw/bp-r1-20261109-meta/bp-r1-rest-20261110.tar`（6.5 GB，不含资产副本、miniconda 和已在 OBS 的 279 个 hdf5；下载回来 md5 `82ad7f42…` 一致）。11-10 17:4x 起 Isaac 对所有人可用：`robodojo-sim <命令>`（`scripts/cluster/node/robodojo-sim`，`bp-r1/sim.sh` 的通用版，`deploy.sh tools` 装到各节点），资产库副本（41 GB）和 Kit 扩展移到 `/shared/opt/robodojo/`（root 只读、不计限额），运行目录默认 `~/robodojo-runs/<run>`，镜像定义和渲染自检放进 `scripts/cluster/deploy/conf/isaac/`；demo 账号作业 352 渲染自检通过（`[rt] cpu rgb (240, 320, 4) mean 63.7`，读到 `/data/robodojo-assets/Assets`）。随后删了整个 `bp-r1/`（chongzheng 178 → 30 GB）；导出作业 346 的 `UNITS` 指向其中的 `units_all.json`（只有已跑完的 cap_runs 读），已复制到 `bp-v2/units_all.json`，重跑时改用它。
  遗留：11-10 16:39 起 wuruihan（477 GB，硬限放宽到 800）；测试账号 demo 的 LIBERO / RoboTwin / OpenWAM 联调环境、checkpoint 和镜像（67 GB，可重建：checkpoint 是公开的 OpenWAM-Alpha-Sim-RoboDojo，镜像定义在 `~demo/t/*.def`）11-10 已删，剩 0.3 GB 脚本和日志、wuqingman（150 GB）超过软限，**11-13 16:39 起会被暂停提交**，需要通知他们把数据移到 OBS；超限的人在作业里一小时内仍能继续写。
- **2026-11-10 计算平台的镜像表**（`chongzheng/cluster-images`，页面 [BanzhiFlywheelWeb#27](https://github.com/Zheng-Chong/BanzhiFlywheelWeb/pull/27) `e998620`，已 `split.sh gateway`）：10081 Slurm 页在节点状态后加「镜像」，列出 `/shared/images/*/*.sif`（公共 / Docker 缓存 / 个人），显示 `--image` 要写的值、用途和警告、基于哪个镜像、大小、所有者、更新时间。数据来自集群网关新的 `GET /gw/v1/admin/images`，`apptainer inspect` 的结果按文件 mtime 缓存，一次约 0.3 s；面板转发为 `/slurm/images`（缓存 60 s），网关转发为 `/api/compute/images`。用途先查 `scripts/cluster/gateway/images.json`，再看镜像的 `description` 标签或 `%help`。现有 12 个镜像都写进了说明表，chongzheng / demo 镜像的用途是按 HANDOFF 推断的。`SKILL.md`、指南、`sim-base.def` 的示例加了 `%labels description`。已部署：5090-10 网关（备份 `slurm_gateway.py.bak-*`）、阿里云面板 `slurm_panel.py` / `slurm.html` / `slurm_skill.md`、5090-10 的 skill，md5 都一致。验证：`test_cluster.py` 新增 `test_image_list`；在 5090-10 上以 slurm 账号试跑 12 个镜像，结果正确；本地网关经隧道接线上面板截图核对；不带密钥访问返回 403，overview 仍 200。部署网关时本机断网，`split.sh` 报 no previous release，实际已切到 `e998620`，`previous` 为 `77bd58d`，没有回滚。
- **2026-11-10 采集回合提前终止**（`chongzheng/datagen-early-abort`）：新 `scripts/datagen/early_abort.py`，`collect.py` 每帧在插件 `step()` 后检查，只在当前帧不满足验收（stable 为 0）时才截断，质检单记 `aborted`（原因、帧号），记为不合格；`--no-early-abort` 关掉，`run_batch.py` 把开关写进 `collection_config.json` 的 `early_abort`，续跑没有该字段的旧批次时不开。目前只接了倒豆子 Plus（`g1d_pour_beans_plus`、`_v2` 两个插件）：两杯接触、干扰物被推动超过限值（这两个插件里本来就只增不减），以及有豆子在两杯腔外、低于开局时较低杯底 15 mm、离两杯当前和开局中心都超过外接球半径 + 3 cm，并持续 15 帧。插件、专家、验收文件都没改（`experts.json` 的 v3 不漂移）。
  失败模式（OBS 上 r1 的 691 条 `ad0ae5b` 回合离线重放，`early_abort.py scan`）：合格 335 条一条都没被截断，narrow 1140 条合格也是 0；不合格 356 条里 317 条（89%）可截断：倒之前 38 条（11%）、倒的过程中 190 条（53%）、倒完到松手之前 89 条（25%），截不了的 39 条（11%）是杯边洒了 1–4 颗、杯子最后没放正、源杯有剩。按帧数算总帧数少 27.5%（每条合格 1700 → 1232 帧）。
  GPU 对照（Slurm `debug` 分区作业 288–291，4 卡，每卡同时跑 2 个关、2 个开的 `collect.py`，同样 24 个 r1 布局，代码是 `ad0ae5b` 加本改动；运行目录 `bp-r1/data/robodojo-runs/ea-ab-20261110/`，HDF5 已删，只留质检单和日志）：两边都是 13/24 合格，每条合格 worker 时间 1426 s → 1223 s（快 1.17 倍；开的一侧先结束、关的一侧后来抢卡更少，偏向保守）。9 次截断都核对过，截断帧上确实有豆子躺在桌面（高度约为桌面加豆子半径）。同一布局两边合格与否有 4 处不同：2511/1、2569/4 两边都没截断（两处都是关的不合格、开的合格，是仿真每次运行的随机性，同一布局重跑帧数也不一样），2507/9 开的一侧倒之前就有 1 颗掉到桌上、2569/1 开的一侧干扰物被推过 2 cm（这一条和验收同一判据）。
  验证：`test_early_abort.py`（判据、`replay`、`collect` 截断与不截断）、`test_datagen.py`；本机 `scripts/datagen` 94 passed（另 11 个缺 transforms3d 的 RSI 测试和 `test_x5_layouts` 没跑）、ruff、`git diff --check`、大文件检查通过，完整 `check.sh` 由 CI 跑。
  遗留：r1 第二批锁定 `ad0ae5b`，`cap_runs` 校验 revision，所以本改动默认只用于之后的批次；其他任务没接判据。
- **2026-11-10 数采 skill 上计算平台**（`chongzheng/cluster-datagen-skill`，页面 [BanzhiFlywheelWeb#26](https://github.com/Zheng-Chong/BanzhiFlywheelWeb/pull/26) `77bd58d`，已 `split.sh gateway`）：用户个人 store 的 `robodojo-datagen-ops` 收进 `scripts/cluster/DATAGEN_SKILL.md`；Slurm 页指南加「B 跑 RoboDojo 仿真数采」（面板 `/slurm/datagen-skill.md`，10081 经 `/api/compute/skill/datagen`），`deploy.sh tools` 和 `add_user.sh` 一并安装 / 链接。已上线：阿里云面板三文件 md5 一致并重启，5090-10 `/shared/skills/robodojo-datagen-ops/`，给已有账号补了 36 个链接。同一 PR 把计算平台三页筛选栏下边距改成 18px（`toolbar filters`）。验证：`test_split.py` 覆盖 datagen 链接改写和下载，13 passed。改 skill 时要同步三处：仓库、阿里云 `datagen_skill.md`、5090-10。
- **2026-11-10 倒豆子 Plus v2 发布和二次训练的准备**（`chongzheng/datagen-beans-plus-v2-prep`）：用户定了数据集 `g1d_pour_beans_plus_v2_505`、平台 `beans_plus@v2` = v1 + v2、训练 v1 + v2 混合从 Plus 6k 热启动 4000 步（lr 5e-5 / warmup 0.05 / min 0.02，4 × 8）；导出、审计、质检视频、上传 ModelScope 在 Slurm 上做，`dsw-1` 多路下载后写 OSS tar。步骤、命令和实测在 `docs/beans-plus-v2-release-and-finetune.md`（开头是采满后的执行清单）。新增 `cap_runs.py`（每个 folder 取 folder_target 条，跨机去重布局，给 export 做 symlink run）、`export_release.sbatch`（Slurm CPU 作业：cap_runs → export → audit → qc_publish）、`pull_dataset.py`（`tar`：按 `sha256.json` 核对、只打包清单里的文件、读回比 sha256；`pull`：备用的 128 路分片 ssh 拉取）；`g1d_train_dlc.py --init` 接受单个 `checkpoint_step_*.safetensors`。registry 条目等导出、上传完有真实数字再加（`released`）。
  核对：OBS 上 5 个 host 目录（含 `slurm-ecs-5090-cb2-0035`、`5090-4` 的 `ecs-5090-cb2-0032`）合格 299 条，都是 `ad0ae5b`，没有跨机重复布局，`cap_runs.py` 干跑 299/505；41 个 batch 记录的 279 个资产文件和 `5090-2` 共享库逐个 sha256 相同。v1 tar 在 OSS 上 sha256 与 registry 一致，Plus / Narrow 6k checkpoint 与 OBS 一致。ModelScope：集群 10:17 登录 ChongZheng，上传 25–28 MB/s；私有仓 `ChongZheng/g1d_pour_beans_plus_v2_505` 已建。`dsw-1` ← 5090 直连只有 2.8–6.7 MB/s（阿里云 NAT 到华为 EIP 丢包），留作备用：`dsw-1:/root/.ssh/bp_v2_transfer` 的公钥追加在 `5090-3`、`5090-6`（注释 `dsw-1 bp-v2 dataset pull`）。
  验证：Slurm CPU 作业 job 265（`export_release.sbatch`，units 的 folder_target 改成 2，20 条）5 分 28 秒、峰值 11.8 GB：cap_runs 4 s、export 288 s（14.4 s/条，505 条约 2 h）、audit 17 s、质检视频 18 s（60 个 mp4），validated；`5090-3` 上 270 条演练导出 validated（206542 帧，8.5 GB），128 路拉到 `dsw-1` 9.08 GB / 1351 s，sha256 全对；本机 `check.sh` 的 ruff / diff / 大文件检查通过，pytest 因缺四手资产在 `scripts/inspire` 收集时中断，去掉需要资产的目录后 180 passed、task inventory 和数据集目录测试通过，完整门由 CI 跑。没导出正式数据、没提交训练、没碰采集作业。
  遗留：补采的 batch 必须仍是 `ad0ae5b` 且不带 `--expert`；`dsw-1` 重建会丢 `/root/.ssh/bp_v2_transfer`；`5090-3:/data/robodojo-runs/bp-v2-exporttest-20261110/`、`dsw-1:/root/bp-v2/g1d_pour_beans_plus_v2_pre270` 是演练数据，正式数据就绪后删。
- **2026-11-10 计算平台并入 10081**（`chongzheng/compute-platform-pin`，页面 [BanzhiFlywheelWeb#24](https://github.com/Zheng-Chong/BanzhiFlywheelWeb/pull/24) `cdef109`，已 `split.sh gateway cdef109`）：产品栏加「计算平台」，有服务器监控、Slurm 集群和 PAI-DLC 三页，在页面里原生重画，每 30 s 刷新。网关新增只读的 `/api/compute/*`，需要登录：转发阿里云本机面板（`dsw_gpu_panel`，`--compute`，默认 `127.0.0.1:10100`）的三个总览和两份 SKILL.md，并从 `scripts/cluster/panel/slurm.html` / `dlc.html` 里取出 `<div class="guide">…</div></details>` 指南块，其中的 SKILL.md 链接改指网关。面板的管理页和 `slurm.py` 提交接口仍走 10100；10100 先保持公开，是否收起以后再定。指南代码块的着色（面板 `bzf.js` 在浏览器里加的）移植成页面的 `cpShell` / `cpJson`，读到指南时上色（[BanzhiFlywheelWeb#25](https://github.com/Zheng-Chong/BanzhiFlywheelWeb/pull/25) `d85edd1`，已部署）。
  验证：`test_split.py` 新增 `test_gateway_compute_platform`，用假面板和真实模板覆盖未登录 401、JSON 透传、指南提取和改链接、非 JSON 或面板出错时 502、未知接口 404、POST 405、面板停掉时 502；4 passed。上线后在阿里云上用发布版起了临时网关（临时账号库），登录后七个接口返回正确（servers 22 KB、slurm 101 KB、dlc 74 KB、两份指南、SKILL.md、未知接口 404）；线上未登录访问返回 401。本地预览三页都用了真实数据（17 台服务器 / 129 卡，Slurm 232 个任务 5 个节点，DLC 200 个任务）。
- **2026-11-10 Slurm 集群运营交接 skill**（`chongzheng/cluster-ops-skill`）：新 `scripts/cluster/OPS_SKILL.md`（`robodojo-slurm-ops`，给接手运营的 agent），内容包括机器和服务、巡检命令、常用操作、排障表、改动流程、用 demo 账号验收、禁止事项。验证：巡检命令在集群上照原样跑通（5 台 `vk=8`，没有 Slurm 之外的 GPU 进程，看板 200）；同步了 5090-10 `/shared/skills/robodojo-slurm/SKILL.md` 和阿里云 `slurm_skill.md`（两处原来还是 04:57 的版本）。
- **2026-11-09/10 Slurm 集群收尾和端到端测试**（`chongzheng/cluster-slurm-e2e-1110`，整合 `chongzheng/cluster-slurm-pilot` 在 #185 之后的提交；逐条细节在 `docs/history/handoff/2026-11-03_2026-11-08.md`「Slurm 试点集群」）：11-09 统一卡池、移出 5090-15、只许密钥登录、用户只能登 5090-10、Apptainer 镜像（`rimg`）和自建镜像、只读看板和 PAI-DLC 看板、渲染设备 0666。11-10 用 demo 账号测：单机和双机 8/16 卡 torchrun（sbatch、rjob）、LIBERO（MuJoCo EGL，宿主和容器）、RoboTwin（SAPIEN Vulkan + 自编 cuRobo 0.7.8，采 2 条）、OpenWAM 策略服务跨节点连通、作业数组、纯 CPU 作业、`rdev` 终端 / Jupyter、Miniforge、`rjob --code --input --output --image`；RoboDojo/Isaac 由倒豆子采集覆盖。
  修复（都已部署）：`/etc/hosts` 的 127.0.1.1 让多机 c10d 汇合卡死；PyTorch 2.7.1 自带 NCCL 2.26.2 all-reduce 必崩（文档改推 2.8/2.9）；节点缺 python3-venv；rjob 多参数命令里 `$RANK` 不展开（改为拒绝）；rjob 作业步骤只有 2 线程；纯 CPU 作业不写 `--mem` 时占整台内存（`job_submit.lua` 补每线程 5333 MB）；新用户第一个带 OBS 的 rjob 失败（obsutil 首次运行，重试一次）；容器里看不到 NVIDIA Vulkan（`apptainer.conf` 把 `/etc/vulkan` 的 ICD 绑进每个容器；先用的 `/usr/share/vulkan` 软链让每张卡被列两次，Isaac Sim 多卡渲染段错误或不出帧，倒豆子 smoke 因此跑不通，11-10 上午已改）；PyTorch 镜像缺渲染库（新 sim-base 镜像）；节点没有 nvcc（`/shared/opt/cuda-12.8`）；`rdev` 无终端时的 `--pty` 报错。实测数字和根因在 `scripts/cluster/README.md`。
  验证：job 号和日志在 `5090-10:/shared/home/demo/t/`（双机 16 卡 all-reduce 3.2–3.5 GB/s、DDP 每卡约单机一半）；倒豆子作业 237（chongzheng 的 `bp-r1/sim.sh` 和 `robodojo-isaac-v2.sif`，1 卡，输出 `bp-r1/data/robodojo-runs/bp-r1-slurm/smoke/237/`）：单进程 3 个布局 859 s 收 2 条，`run_batch --per-gpu 4` 8 个布局 1711 s 收 5 条（每卡约 17 次尝试/小时，GPU 95% 满载、显存 26 GB），被拒的都是豆子洒到杯外；`test_cluster.py` 9 passed，ruff；`check.sh` 本机缺 `Assets/` 和 trimesh 的 17 个 dexhands / inspire 测试之外通过。
  遗留：`bp-r1/sim.sh` 的注释把卡死归因于计算节点上没有 `XDG_RUNTIME_DIR`（`/run/user/<uid>`），11-10 实测目录不存在时照样渲染，Kit 日志里也没有等锁，根因是 ICD 重复（它设的 `XDG_RUNTIME_DIR`、`VK_DRIVER_FILES` 无害，可留）；倒豆子缺口 235 条可以派发了（正式采集未提交）。demo 家目录的测试环境和 24 GB OpenWAM checkpoint 留着复测；OBS `Employee/demo/slurmtest/` 几百 KB 删不掉；跨机只有 25 Gbit/s 以太网。
- **2026-11-10 子集基准的分析视图**（`chongzheng/platform-bench-analysis`，页面 [BanzhiFlywheelWeb#19](https://github.com/Zheng-Chong/BanzhiFlywheelWeb/pull/19) `85d235b`）：子集基准抽屉加「分析」，切分有泛化等级、诊断维度 × L1–L3（取条目 `by_level`）、场景（env_cfg）、任一维度档位（逐回合，按 `benchmark.json` 的 `levels`，G1–G3 内也能筛），可切严格 / 任务判据。多个模型并排；合并前基准上的部分评测（已停的 Plus 20k）按模型版本合成一列，标覆盖率（234/975），没有逐回合记录。另有专家复跑列。点格子下钻到数据看板，只列那些回合（同一布局的重跑都列出），带严格判据成败；合并评测的「看回合」按 `merged_from` 找回合（之前是 0，现在 975）。评测条目表在有任务判据时加一列，`by_level` 显示在等级下。无子集基准不显示分析。
  数据：`pour_beans_plus_bench.py score --episodes <sidecar 目录> --expert-episodes <专家 sidecar>` 往 result.json 加 `layouts`（325 个，带 subset / set / levels / expert）、`episodes`（逐回合严格和任务结果）和 `episode_records`。sidecar 只剩 5090-1、5090-4 和 OBS 上 0028/0030 的打包，5090-5 和 5090-2 的丢了：逐回合覆盖 Plus 895/961、Narrow 905/961，专家 316/417。按等级、诊断档位、场景的切分用整组结果，和报告完全一致（G0–G3 Plus 46/75、59/149、38/145、4/143；场景视觉 L1/L2/L3 23/43/23%）；任一维度切分只用有记录的回合（物体 L3 7/162 = 4%，和报告一致）。两条合并评测的 result.json 合并后用 `r2s publish` 重新发布（运行目录 `5090-2:/data/robodojo-runs/bp-bench-analysis-20261110/`，发布前确认 `dsw-1` 快照）；上线方式是 `r2s deploy` 本 PR 的合并提交 + `split.sh gateway 85d235b`。
  `core.py` 同步时的 `KeyError: 'auto'`：线上不会触发（线上 0 条记录缺 `auto`，`core.update` 总会写 `auto`），只出现在本地预演手插的记录上，没改代码。
  验证：本地预演服务（线上数据副本）逐个切分截图核对报告、下钻到视频、robodojo@v1 / blocks@v2 不变；`test_datagen.py` 的 `score` 覆盖 `--episodes`；本机 `check.sh` 去掉缺资产的测试后 134 passed，ruff、页面脚本、`test_dataset_catalog.cjs` 通过，完整门由 CI 跑。
- **2026-11-09 测试基准支持子集，倒豆子 Plus 合并成一个基准**（`chongzheng/platform-bench-subsets`，页面 [BanzhiFlywheelWeb#18](https://github.com/Zheng-Chong/BanzhiFlywheelWeb/pull/18) `d65499f`）：基准可带 `subsets`（`id`、`name`、`scored`、各自 `generalization`，基准自己的是包络），条目带 `subset`；条目唯一键改为任务 + env 配置 + 布局 seed（`benchmarks.py`）。启用后子集和条目一样不能改；已提交的评测在基准弃用后仍可编辑，新评测不能再挂弃用基准；评测申请带 `benchmark_subsets`。页面按子集出分，总分和榜单只算计分子集，榜单按子集分列，回合按 task + env_cfg + seed 匹配，测试 Prompt 列子集、result.json 带 `subset`。没有子集的基准显示不变。脚本：`pour_beans_plus_bench.py score`（从 sidecar 或旧 result.json 出合并结果，计分子集只算 G0–G3），`pour_beans_plus_failures.py` 按 env 配置 + seed 认组。
  上线（[PR #215](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/215) 合并 `cfe1818`）：`r2s deploy cfe1818`、`split.sh gateway d65499f`。迁移前确认 `dsw-1` 23:33 快照；经写 key（`Aliyun` 上 10081 的 SSH 转发）建并启用 `pour_beans_plus@v1`（17 条目、9 子集），弃用 9 个按组基准；每个模型一条合并评测 `owam-bp-{plus,narrow}-20261108`（`merged_from` 记 9 条旧评测，旧记录保留），`result.json` 由 `score --results` 从 18 份线上 result.json（与状态目录逐字节核对）合并，运行目录 `5090-2:/data/robodojo-runs/bp-bench-merge-20261110/`，`r2s publish`。`owam-bp-plus20k-*-20261109` 7 条部分评测（已取消）留在旧基准上不合并，弃用后仍可编辑。线上：Plus 计分子集 147/512（29%）、Narrow 65/514（13%），G0–G3 和失败归因报告一致，诊断子集标「不计分」；robodojo@v1、blocks@v2 等无子集基准新旧页面逐行相同。本机经转发读不动 2.4 MB 的物体列表（约 20 KB/s，网关本机 1 s），页面核对是把线上迁移后的条目载入本地服务（同一代码）看的。
  验证：`test_server.py` 基准子集 / 唯一键 / 弃用后编辑、`test_datagen.py` 的 `score`；本机缺四手资产和 LFS，`check.sh` 里除 `scripts/inspire|dexhands`、`test_aurora_integration` 和 `scripts/g1d|objects` 外的测试 144 passed，ruff、task inventory、`test_dataset_catalog.cjs` 通过，完整门由 CI 跑。
- **2026-11-09 AtomBench 全拒的修复**（`chongzheng/ds-qc-meta-layout`）：AtomBench-CobotMagic-lerobotv3 的 episodes 元数据放在 `meta/episodes/chunk-000.parquet`（标准是 `chunk-000/file-000.parquet`），`ds_qc.py` 没读到，1500 条全报 10005、视频也没查；现在两种放法都认（`test_ds_qc.py` 新增，需 pyarrow，`dsw-1` 上对 AtomBench 和 anubis 实测各 100 条）。19:38 用户恢复挂载（容器层这次没丢，数据后端、隧道都在），`/root/ds_qc.py` 已按 `main` 放回；看不到 `total_mem_limit` 是否生效（`/etc/dsw/instance/extra-info` 不含高级配置）。
- **2026-11-09 FMB 插块与装配作为单独资产库导入**（`chongzheng/objects-fmb-library`，页面 [BanzhiFlywheelWeb#17](https://github.com/Zheng-Chong/BanzhiFlywheelWeb/pull/17) `c7d50dc`）：`scripts/objects/fmb.py` 把 FMB 官方 STEP（CC-BY-4.0）转成 452 件 `Assets/Object/FMB/Rigid/`：54 根插块 × 8 色、3 块插孔板（`fmb.holes` 写孔和插块对应、插入端、间隙）、2 个翻转工装、3 套互锁装配（`fmb.assembly`）。碰撞体按截面精确分解，孔只外扩不收紧（碰撞体间隙 1.22–1.65 mm）；质量按 600 kg/m³ 估计，板子超 0.5 kg 运行上限。`OBJECT_LIBRARIES` 加 `FMB`（Blocks 之后），页面 `DIR_LIBS` 加 `FMB: 'fmb'`；名称 452 条进 `object_names.json`（`#660000` 配色表叫 brown、渲染是暗红，名称用深红色）。详细见 `real2sim/ASSETS.md`「FMB」。
  验证：`5090-2:/data/robodojo-runs/fmb-20261109-170208/` 上 `check_object.py` 452/452 落地通过（倾角 ≤ 0.01°、速度 ≤ 0.003 m/s，渲染和 `check.json` 在运行目录 `real2sim/objects/Rigid/`）；新增 `check_fmb_insertion.py`：3 块板 × 9 种插块对准孔下落，短、长两种 54/54 穿到地面，对照组偏 3 mm 时 26/27 卡在板上（大号椭圆偏在长轴尖端，滑回孔心插进，属正常）。CPU：`test_fmb.py`（凸分解铺满、孔不收紧、名称）、`test_server.py` FMB 库扫描；本机按 CI 装四手资产后 `check.sh` 全过。
  上线：[PR #210](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/210) 合并 `16b8383`，`r2s deploy 16b8383`、`split.sh gateway c7d50dc`；管理员临时会话建资产库记录 `fmb`「FMB 插块与装配」，452 件写 `library: fmb`、`twin: false`（378 件是颜色变体），`r2s publish` 了 452 件的 `sim.png` / `check.json`。发布时运行目录里带上了仓库的 47 个登记文件（照片等，45 个内容相同、`paper_knife` 的 `REPORT.md` / `delivery_report.json` 是旧版），已用 `r2s publish` 备份目录 `state/backups/publish-20261109-174012` 原样换回（内容和修改时间都核对过）；以后发布只传 `fmb_*`。
  11-09 18:5x `dsw-1` 实例重建（`/root` 清空，NAS 上的资产库和 `r2s-data/state` 还在）：`split.sh install-data`（新隧道密钥，阿里云 `authorized_keys` 换掉旧的 `r2s-data-tunnel@dsw-1` 行，备份 `authorized_keys.bak-dsw1-rebuild-*`）、`split.sh data c7d50dc`，两条隧道和服务恢复；`backup.env` 按原值写回、`known_hosts` 补上 5090-2（指纹核对过）、装了 `rsync`，状态快照循环重新跑起来。然后提交资产库 `20261109-185704-c7c2f6`，用户批准为 release 15，`r2s sync-assets` 后共享库 452 件、1356 个文件，平台 452 件 `in_library` true、都在 `fmb` 库。
  提交方法备查：本机 `ssh -f -N -L 10081:127.0.0.1:10081 Aliyun`，再 `python3 BanzhiFlywheelWeb/asset_client.py submit --root <含 Assets/Object/FMB 的目录> Assets/Object/FMB --url http://127.0.0.1:10081 --key-file ~/.r2s_write.key --note ...`（目录是 `5090-2:/data/robodojo-runs/fmb-20261109-170208/submit`，本机副本在 worktree `RoboDojo-fmb/.cache/submit`）；批准后 `r2s sync-assets`，平台上 `in_library` 变 true。没做机器人抓取 / 插入任务。
- **2026-11-09 OSS 挂载断开的防护**（`chongzheng/ds-oss-guard`）：16:59 清洗 AgiBotWorld-Beta（4 读进程）时 `ossfs2` 被所在容器（8 GB 上限）OOM 杀掉，12:22 那次在批次之前、只有巡检在读。实例临时凭证读不了这个 bucket，只能经挂载读。`ds_qc.py`：默认 2 个读进程；`running` 状态记 `pid`，进程不在了就算中断、`next` 重排；`next` 每个数据集前真读一次目录，挂载断了就停整个队列。`QC.md` / `PATROL.md`：扫描加清洗合计 ≤ 3 个读进程（原 6），预检改为真读目录（断开后 `mountpoint` 仍成功），记录 `dmesg` 里的 `ossfs2` OOM。批次结果：bimanual-assembly 778/800、armnetbench 1216/1219 通过，AtomBench 完成（数字待挂载恢复后读），Beta 和 so101 中断；日志另存 `/mnt/workspace/r2s-data/ds_qc/batch_20261109.log`。验证：`test_ds_qc.py` 4 passed、ruff。
- **2026-11-09 数据集页默认条目式、加宽「形态 / 本体」**（`chongzheng/ds-list-default`，[BanzhiFlywheelWeb#16](https://github.com/Zheng-Chong/BanzhiFlywheelWeb/pull/16) `7c04ac3`）：默认视图改为列表；「形态 / 本体」列最小 220px（RoboMIND 从 6 行变 2 行），数据集名列允许长 id 断行，表格在 1154px 内容宽度下不再横向溢出。已部署 `split.sh gateway 7c04ac3`。验证：`node test_dataset_catalog.cjs`、页面脚本 `node --check`、本地网关预览截图、Web CI。
- **2026-11-09 数据集页去掉「盘点与 OSS 扫描进度」卡片**（`chongzheng/ds-drop-scan-card`，[BanzhiFlywheelWeb#15](https://github.com/Zheng-Chong/BanzhiFlywheelWeb/pull/15) `5ec49e8`）：按用户要求删卡片、巡检状态标签和只服务它的函数；`/api/datasets/status` 不变（巡检是否活着看 `patrol.updated`），盘点文件替换后页面照旧自动重读。`PATROL.md`、`DATASET_INVENTORY.md` 相应改写。已部署 `split.sh gateway 5ec49e8`，线上页面确认没有卡片、质检视图还在。验证：`node test_dataset_catalog.cjs`、页面脚本 `node --check`、Web CI。
- **2026-11-09 质检按数据清单逐个转 LeRobot v3 并清洗**（`chongzheng/datasets-qc-lerobot`，[BanzhiFlywheelWeb#14](https://github.com/Zheng-Chong/BanzhiFlywheelWeb/pull/14)）：协议 `scripts/datasets/QC.md`，脚本 `ds_qc.py`（`convert`：原生 v3 不复制、v2.1 用 lerobot 官方各步转到 OSS `/mnt/data/lerobot_v3/<id>/`、按任务分目录的合集逐子集处理；`clean`：H20 通用规则按 fps 换算，问题码沿用 H20）。和 H20 的差别：短时跳变 10009 只记录，跳变门槛另需超过该维 p99 × 4（只用量程 × 2% 时 anubis 拒 96%）；深度视角不查黑帧；视频总帧数超过 5000 万不解码。页面「数据平台 · 质检」主表改成清单（124 组），点开看问题码、子集、逐条 Episode；AgiBotWorld Alpha 单列一行进原 H20 视图。已部署 `split.sh data|gateway 4ae8ed2`。
  结果：anubis_bimanual2 94/100 通过（6 条持续跳变）；t01_piper v2.1 转换 3 分钟，128/128 通过。`dsw-1` 上 `/root/ds_qc_batch.sh` 正在后台依次跑 so101 towel（被中断，要用新代码重跑）、bimanual assembly、armnetbench、AtomBench（15 子集）、AgiBotWorld-Beta-lerobotv3（211 子集，视频不解码），日志 `/root/ds_qc_batch.log`，进度 `python3 /root/ds_qc.py status`。
  验证：`test_ds_qc.py`（采样、跳变、极值、结构）、`test_split.py` 新增经网关的 `/api/qc/datasets*` 测试，6 passed；本地网关 + 真实结果预览主表、详情、筛选、抽屉和两子集合集；线上接口和页面已确认是新版本。
  遗留：Alpha 的 H5 + mp4 → v3 专用转换器、HDF5 / RLDS 等格式转换器、清单数据集的人工复核（`QC.md` 第 5 节）。
- **2026-11-09 dsw-1 实例重启后恢复数据后端**（只改 HANDOFF）：`dsw-1` 的 ossfs2 12:22 被容器内存 OOM 杀掉，用户 14:2x 重启实例修好 OSS 挂载，但容器层的 `/root/r2s-data`（代码、密钥、`run.sh`、`backup.env`）和 `~/.ssh/r2s_data_tunnel` 跟着丢了，数据平台后端一度停服。恢复步骤（下次照做）：`split.sh install-data` → 把它打印的新公钥换进 `Aliyun:~/.ssh/authorized_keys` 里 `permitlisten="127.0.0.1:18766"` 那一行（旧文件留在 `authorized_keys.bak-20261109-dsw1`）→ `split.sh data <sha>` → 写回 `/root/r2s-data/backup.env`（`R2S_BACKUP_HOST=root@116.63.180.90`、`R2S_BACKUP_PORT=34142`），把 5090-2 的主机指纹加进 `known_hosts`（核对过是 `SHA256:ycYJQcWA…`）→ `apt-get install -y rsync`（容器层，重建后没有）→ 再跑一次 `install-data`，让备份循环起来。验证：`split.sh status` 显示两条隧道都 up，数据集状态、资产库、`/api/qc/*` 都返回 200，14:53 手动跑了一次备份，成功（`r2s-backups/5090-2/20261109-144816`），质检默认批次的缓存已预热。巡检报告还停在 11-08 11:34，OSS 断开期间巡检没有跑。
- **2026-11-09 数据平台 · 质检接入 H20 质检流水线**（`chongzheng/platform-data-qc`，[BanzhiFlywheelWeb#12](https://github.com/Zheng-Chong/BanzhiFlywheelWeb/pull/12)、[#13](https://github.com/Zheng-Chong/BanzhiFlywheelWeb/pull/13)）：H20 上旧质检网页（`dsw-share1:/mnt/data_quality_check/web/quality-pipeline/current`）的后端移植成 `BanzhiFlywheelWeb/qc.py`，由 `dsw-1` 数据后端提供 `/api/qc/*`，读 NAS 上的 `/mnt/workspace/data_quality_check/`（整目录 16.4 GB 已从 `dsw-share1` 本地盘 rsync 过去；批次里记的旧路径 `/mnt/data_quality_check` 由 `qc.py` 换算）。页面「数据平台 · 质检」有四个视图：概览、工作台、关联文件、规则；Episode 和文件详情在抽屉里，可导出 CSV。人工复核只有数据平台管理员能写，署名取账号，存 `$DATA_STATE/qc_reviews.sqlite3`。约定：流水线运行中写本地盘，跑完整体同步到 NAS（SPLIT.md「质检结果」）。
  验证：在 `dsw-1` 上对 NAS 副本做 31 个查询，结果和旧服务逐字段一致（6 个批次的概览和规则、文件、列表、详情）；用真实数据本地预览四个视图；`test_split.py` 加了网关路由、只有管理员能复核、署名、导出的测试，`src/real2sim_platform` 32 passed。已部署 `split.sh data|gateway 49b4781`，默认批次缓存已预热（概览冷读约 40 s，之后 0.02 s）。#13 修了概览按 Episode 逐条打开复核库的问题：复核库在 NAS 上，修之前每次请求要 141 s。
  遗留：旧服务（`dsw-share1` 127.0.0.1:18761、quality-public、cloudflared）和本地目录由用户自己停用和清理。
- **2026-11-09 数据集列表改列、巡检改成一天一次**（`chongzheng/platform-simds-columns`，[BanzhiFlywheelWeb#11](https://github.com/Zheng-Chong/BanzhiFlywheelWeb/pull/11)）：仿真平台「数据集」列表去掉「采集数据」列，「回合」改为「Episode」，新增「时长」（registry 的 frames ÷ fps，`sim_datasets.parts()` 带上 `fps`），「平台回合」改为单行的「合格」（合格数 / 发布到平台的 Episode 数）；任务列截断、不换行。组成表和看板同样改。具身数据清单巡检超过 26 小时没报告才标红（原来 1 小时）。验证：内联脚本语法、`test_dataset_catalog.cjs`、`src/real2sim_platform` 32 passed；本地预览列表和看板。
- **2026-11-09 专家脚本版本和数据看板**（`chongzheng/platform-expert-versions`，[PR #198](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/198)、[BanzhiFlywheelWeb#10](https://github.com/Zheng-Chong/BanzhiFlywheelWeb/pull/10)）：版本登记在 `scripts/datagen/experts.json`，每个版本是插件 + commit + 它 import 到的全部源文件的 sha256；从 git 回填了 14 个任务的 17 个版本。用 `experts.py list|status|add|materialize` 管理，`collect.py` / `run_batch.py --expert vN` 在代码不符时拒绝运行，`quality.json` 和 registry 都写 `expert`。平台：任务详情有「专家版本」，采集向导可选版本（服务端校验）；「数据质检」改成从「数据集」进入的「数据看板」，只留「标记问题」（F），合格 = 严格判据成功且没被标记。3 个不在 `main` 历史里的版本 commit 打了 tag `experts/<task>-vN`。
  - 验证：CI 通过；本地预览了看板、标记、任务详情和向导。没跑 GPU 采集。
  - 遗留：当前 `main` 上多数任务和最新版本有差异（共享的 `scripted_demo.py` 后来又改过），下次正式采集前先 `experts.py status`，确认改动后 `add` 一个新版本。说明在 `scripts/datagen/SKILL.md`「专家版本」。

- **2026-11-08 HANDOFF 精简和 PR 整理**（`chongzheng/docs-gpu-hosts-15`，[PR #196](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/196)）：内网 5090 更新为 `5090-1` … `5090-15`（`AGENTS.md`）；原 2275 行 HANDOFF 按周原样归档到 `docs/history/handoff/`，本文件重写为当前状态 + 待办；交接规则加上归档要求。同一会话合并了 #185、#194、#195（`main` 合进 PR 分支解决 `HANDOFF.md`、`scripts/check.sh` 冲突，CI 通过），并清理了已合入的分支和 worktree。验证：`git diff --check`，脚本核对原文每一行非空内容都在归档里，`test_sand3d.py` / `scripts/cluster` 本地通过。
- **2026-11-08/09 倒豆子 Plus 评测和失败归因**（#197）：两份 OpenWAM 6k 各 961 个有效回合，平台 18 条评测记录和头部相机视频已发布；归因报告和下一轮 500 条配方（布局 `recipe` 模式、采集插件 `g1d_pour_beans_plus_v2`）。本地 `check.sh` 282 passed。
- **2026-11-08 Sand3D 公开刚体导入**（#194、#195）：1970 候选 → 1389 转换 → 967 通过落地和渲染，已入资产库；`object_names.json` +1389 条。抓取、任务都没验。
- **2026-11-06/08 Slurm 试点集群**（#185）：见「服务器」和上面 11-09/10 一节；OBS 挂载在 15 台上可写，但 key 没有删除权限，挂载里 `rm` / `mv` 会报 I/O 错误。
- **2026-11-06 倒豆子 Plus 窄泛化对照组**（[PR #192](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/192)、#193）：深圳实验室只泛化杯位和干扰物，12 台 5090 采 3679 次、1140 合格，导出 1000 回合 / 25.5 GB，`audit.py` 1000/1000；发布到 OSS、ModelScope 私有、数据质检，平台数据集草稿 `beans_plus_narrow@v1`，DLC 训练已提交，`r2s deploy 1254cb3`。没做开环回放抽查。
- **2026-11-06 办公室 `real_scene1` 按照片重建三版**（#188–#191）：撤销房间平移，办公桌靠窗，加两层 L 形侧柜、木纹、库里的杯子和篮子，西墙西移 0.4 m；`check_scene.py` 31/31，RTX 对色 |ΔL\*| 4.7，`g1d_general_pickup` seed 0 成功。资产库待审核（见上）。
- **2026-11-05/06 倒豆子 Plus 分级泛化基准**（[PR #183](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/183)）：325 个专家可解布局冻结在 seed 1320–1328，平台建了 9 个基准；没用策略实跑。
- **2026-11-04/05 G1-D 黑色外观件和四只灵巧手进本体管理**（PR #177）：`r2s deploy 231eb87`，封面重渲不再陷进地板；`g1d_mobile` 封面没重渲。
- **2026-11-04 公开数据集巡检**（BanzhiFlywheelWeb #3–#6）：数据清单随 `/mnt/data/datasets` 盘点自动刷新，巡检协议 `scripts/datasets/PATROL.md`。
- **2026-11-03/05 倒豆子 Plus 任务和 1000 条数据**（#179）：任务、54 只训练杯池、专家、五维泛化布局；`g1d_pour_beans_plus_1000` 上传 ModelScope 私有 `ChongZheng/g1d_pour_beans_plus_1000`。

更早的任务见归档。

## 历史归档

`docs/history/handoff/`（2026-11-08 从本文件原样移出，按日期从新到旧）：

| 文件 | 内容 |
| :-- | :-- |
| `2026-11-03_2026-11-08.md` | 倒豆子 Plus、办公室重建、平台拆仓 / 资产库 / 模型管理、数据集巡检、灵巧手、刚体豆、Slurm、Sand3D、倒豆失败归因等 43 节 |
| `2026-10-27_2026-11-02.md` | 平台测试基准 / 评测 / 数据质检、积木任务和数据、红豆标定、倒半杯、毛巾、RSI 协议等 90 节 |
| `2026-10-20_2026-10-26.md` | 平台登记向导、深圳实验室、G1-D 桌面 / 移动版、夹爪、RSI 资产、Motus 评测等 42 节 |
| `2026-10-13_2026-10-19.md` | 流水线规范化、办公室量杯倒豆数据等 3 节 |
| `sessions.md` | 各会话分支的一行摘要（原文件开头） |
| `timeline.md` | 10-13 至 11-02 按天的简短历史 |
| `status-snapshot-2026-11-08.md` | 精简前的「项目状态」「剩余事项与风险」「下一会话」原文 |

更早的逐次实验细节：`git show 4fb9290:HANDOFF.md`。

## 2026-11-14 pilot initialization repair
15 runtime aliases now preserve canonical 54/58 dimensions in _robot_info.json. Preflight checks 30 Hz and camera names before leasing a GPU. Exit zero without result and HDF5 is initialization_failed, never a physical completion. Twelve original logs are archived under runs/roborsr-dex30-20261113/archive/20261114_missing_robot_info; all 15 jobs await idle GPUs.

## 2026-11-14 09:30 CST entry repair
Five retried jobs received GPUs but failed before motion: three policy TASK_ENV keyword mismatches and two Shenzhen scene category errors. Fix entry signature and derive real_scene5 instead of real_scene5_shenzhen. Preflight now verifies policy keyword and actual room USD for all fifteen layouts. Six focused tests pass; full gate remains blocked by missing migrated qc_lerobot. Preserve failures, then retry without changing physics.
