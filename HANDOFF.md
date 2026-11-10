# Project Handoff

更新时间：2026-11-10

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
- **数据**：全部登记在 `scripts/datagen/registry.json`（含位置、发布地址、验收、专家版本 `expert`）。专家版本登记在 `scripts/datagen/experts.json`；平台不做人工质检，合格就是严格判据成功且没被标记问题。最近的是 `g1d_pour_beans_plus_1000`、`g1d_pour_beans_plus_narrow_1000`（ModelScope 私有 + OSS tar）；积木 7 份、分拣 2 份还没上传（`incomplete`）。
- **测试基准**（平台「评测 · 测试基准」）：`pour_beans_plus@v1`（325 个布局，seed 1320–1328，清单 `real2sim/tasks/g1d_pour_beans_plus/benchmark.json`；子集 G0–G3 计分，5 个单维诊断不计分，取代按组的 9 个 `pour_beans_plus_*@v1`）、`block_pattern@v1`、`block_sort@v1`、`pour_beans@v1/v2`、`pour_mcups_eps380@v1`、`robodojo@v1`（上游 54 任务）。
- **平台 BanzhiFlywheel**（`src/real2sim_platform/`，页面 / 网关 / 账号 / 数据后端 / 资产库在子模块 `BanzhiFlywheelWeb/`）：阿里云网关 `r2s-gateway` + `5090-2` 仿真后端（`r2s deploy <sha>`，只读 release + 状态目录 `/data/r2s-platform/state/`，每小时备份到 `dsw-1`）+ `dsw-1` 数据后端和长期资产库（`split.sh gateway|data <sha>`）。新资产走 `asset_client.py submit` → 管理员在「资产 · 资产入库」审核 → `ssh 5090-2 r2s sync-assets`（10 分钟定时器也会同步）。**11-06 16:54 起网关 10081 只放行 WireGuard**：`5090-2` 和本机直连会被 reset，脚本调 API 要走 `Aliyun` 上的 `127.0.0.1:10081` 或 SSH 转发（做法见归档 11-06 办公室第三版）。详细规则见 `AGENTS.md`「Data Platform on `5090-2`」。

## 服务器

- **GPU**：`5090-1` … `5090-15` 共 15 台同一内网（`192.168.0.x`）的 8 × RTX 5090，与别人共用；`5090-7/8/9` 即 `rtx5090-138/162/180`。每卡最多 4 个仿真进程（每个约 6.5 GB），先看 `nvidia-smi` 再用；停进程按 `/proc/<pid>/cwd` 只停自己运行目录里的。运行目录 `/data/robodojo-runs/<批次>/`。
- **磁盘**：`5090-1/2/5` 的 `/data` 快满（`5090-5` 约 3 GB，仿真自己写的回合视频会涨），大批输出先 `df -h /data`。原始数据可直接写华为 OBS：15 台挂载了 `/obs/Public`、`/obs/Employee`（key 不能删除，只写终版文件）。
- **Slurm 集群**（运维 `scripts/cluster/README.md`，交给运营 agent 的 skill `scripts/cluster/OPS_SKILL.md`，用户和 agent 看 `scripts/cluster/SKILL.md`，看板 <http://123.56.183.38:10100/slurm>，登录后也在 10081「计算平台」）：`5090-10`～`14` 共 40 卡一个卡池（5090-15 11-09 移出）；`5090-10` 是登录兼开发机，用户 `ssh -p 34152 <拼音>@116.63.180.90`，`rdev` 交互（`debug`：每人 4 卡、24 h），`sbatch` / `rjob` 排队（`gpu`：每人 16 卡、7 天）；节点上只有 Slurm 作业，别直接在这 5 台上起进程。镜像 `rimg`（Apptainer），仿真用 `/shared/images/common/sim-base-v1.sif`，nvcc 在 `/shared/opt/cuda-12.8`。
- **平台和共享库**：平台在 `5090-2`；共享资产库 `5090-2:/data/robodojo-assets/Assets` 是长期资产库的同步副本，直接改动会被换回。别的机器没有共享库和 `/data/robodojo-assets/sources`（SimReady / GenieSim 杯子会是断链空壳），运行目录的 `Assets/` 要从共享库按需拷。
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
- **共享库倒豆布局**：`g1d`、`g1d_counter`、`g1d_lab` 的旧倒水 / 杯对杯布局是 4 mm 豆子参数，和当前 `build_asset.py`（5.6 mm）不一致。
- **可能残留的占卡进程**（来自旧记录，用前确认）：`5090-6` tmux `motus380-8111`、`rtx5090-180`（`5090-9`）tmux `ewam-8121`。
- 精简前的完整状态、风险和下一会话清单在 `docs/history/handoff/status-snapshot-2026-11-08.md`，其中仍可能有没搬过来的长尾条目。

## 下一会话

1. 读本文件、`git log origin/main`、相关 SKILL 和 `scripts/datagen/CONTRACT.md`，从最新 `origin/main` 开 worktree 短分支。
2. 倒豆子 Plus：第二批 505 条在 Slurm + 5090 上采集（11-10 11:45 时 308/505，预计 14:00–14:30 采满）；采满后按 `docs/beans-plus-v2-release-and-finetune.md`「执行清单」导出（Slurm CPU 作业 `export_release.sbatch`）、上传 ModelScope、`dsw-1` 写 OSS tar、提交混合热启动训练，再登记 `g1d_pour_beans_plus_v2_505` 和 `beans_plus@v2`。和 DLC 20kdecay3k 两个作业（`dlc6gim8bnbm0qj4`、`dlc6qi7m38rsznte`）的评测比较。评测原始数据在 `5090-4/5` 的 `/dev/shm`，重启就没了，要留先打包。
3. 积木 / 分拣 9 份数据上传（`scripts/datagen/SKILL.md` 第 8 步），原子任务和新造型补测试基准。
4. 处理「待人工处理」里需要动代码的项（G1-D 手臂力矩）和开着的 PR。
5. 数据清洗：看「数据平台 · 质检」上 `dsw-1` 后台批次的结果，拒绝率异常的数据集复核规则；接着做 AgiBotWorld Alpha 的专用转换器（`QC.md` 第 5 节）。
6. 现场采集（卷尺、ChArUco、机器人相机画面）后跑 `overlay.py` / `acceptance.py`。

## 最近任务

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
