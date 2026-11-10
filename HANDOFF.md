# Project Handoff

2026-11-10 本机与 5090-2 整合分支 `codex/local-server-20261110`：纳入倒豆 Plus v2 发布/训练准备、九华山 G1-D 标定配置、测试立方体生成器。完整 CPU 检查 341 passed、6 skipped、82 subtests；未执行 GPU 仿真、发布、部署或训练。该批整合仅同步两端，GitHub 主线不变。

2026-11-10 三端分支整理：Slurm PR #218 已进主线；本批整合 G1-D 手腕外观（#180）、RSI 终评和发布工具（#200）、四手抓杯与搭积木（#181、#187）、数据扫描与 LeRobot 统计（#202）。保留各项历史验证和限制；完整 CPU 检查通过（339 passed、6 skipped、82 subtests）；CI 补装 PyArrow，扫描回归测试兼容 macOS 和 Linux 的进程查询。未重跑 GPU 仿真、发布数据或部署平台。毛巾草稿（#199）和仍在迭代的 RSI X5 专家保留。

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
- **Slurm 集群**（运维 `scripts/cluster/README.md`，用户和 agent 看 `scripts/cluster/SKILL.md`，看板 <http://123.56.183.38:10100/slurm>）：`5090-10`～`14` 共 40 卡一个卡池（5090-15 11-09 移出）；`5090-10` 是登录兼开发机，用户 `ssh -p 34152 <拼音>@116.63.180.90`，`rdev` 交互（`debug`：每人 4 卡、24 h），`sbatch` / `rjob` 排队（`gpu`：每人 16 卡、7 天）；节点上只有 Slurm 作业，别直接在这 5 台上起进程。镜像 `rimg`（Apptainer），仿真用 `/shared/images/common/sim-base-v1.sif`，nvcc 在 `/shared/opt/cuda-12.8`。
- **平台和共享库**：平台在 `5090-2`；共享资产库 `5090-2:/data/robodojo-assets/Assets` 是长期资产库的同步副本，直接改动会被换回。别的机器没有共享库和 `/data/robodojo-assets/sources`（SimReady / GenieSim 杯子会是断链空壳），运行目录的 `Assets/` 要从共享库按需拷。
- **环境**：仿真 `/root/miniconda3/envs/RoboDojo`（Isaac Sim 5.1），导出 `robodojo-lerobot`（lerobot 0.4.4），上传 `/data/robodojo-runs/ms-venv`。`dsw-share1/2`（8 × H20）也能跑 Isaac，安装包备份在 NAS（归档 11-03 dsw-share1）。服务器 `/usr/local/bin/ffmpeg` 不带 libx264，新环境要链系统 ffmpeg。

## 进行中（开着的 PR）

- [PR #199](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/199)（草稿）：G1-D 叠毛巾和擦桌子；叠毛巾专家尚未全部通过，保留分支。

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
2. 倒豆子 Plus：按配方采 500 条（命令见失败归因报告第五节），和 DLC 6k / 20k 两个作业的结果比较。评测原始数据在 `5090-4/5` 的 `/dev/shm`，重启就没了，要留先打包。
3. 积木 / 分拣 9 份数据上传（`scripts/datagen/SKILL.md` 第 8 步），原子任务和新造型补测试基准。
4. 处理「待人工处理」里需要动代码的项（G1-D 手臂力矩）和开着的 PR。
5. 数据清洗：看「数据平台 · 质检」上 `dsw-1` 后台批次的结果，拒绝率异常的数据集复核规则；接着做 AgiBotWorld Alpha 的专用转换器（`QC.md` 第 5 节）。
6. 现场采集（卷尺、ChArUco、机器人相机画面）后跑 `overlay.py` / `acceptance.py`。

## 最近任务

### 裁纸刀平台封面（2026-11-10）

- 从 5090-2 的 `47fee437` 纳入独立的封面改动：首张预览使用干净模型图，测试道具不进入封面。保留主线登记版本；服务器上的重新登记和未提交文件仍在原分支。完整 CPU 检查 341 passed、6 skipped、82 subtests；未运行 GPU 渲染或发布。

### 测试物体生成器（5090-2，86177ce4）

- 2026-11-05：按平台标准流程新增 Rigid/test_object/00000（测试用物体，10 mm 乳白半透明 PP 实心立方体）。登记由徐鹤鸣建，经其授权用 API key 补齐字段并确认（real-object-v3，revision bd93fcc6…）：质量登记 100 g 与 10 mm PP 立方体矛盾（约 0.9 g），经登记人同意改为按密度估计 0.9 g；变体数量由 1 改为 0。生成脚本 scripts/objects/make_test_object.py（复用 make_plastic_cups 的 save/clear_pp），object_names.json 加条目；check_object.py 落地通过（z 5.0 mm、倾角 0.23°、速度 0.0011 m/s），preview 已 r2s publish 到平台；复位与再次加载未单独测试。资产已提交长期资产库，待审核后 r2s sync-assets。

### 九华山 G1-D 标定配置（5090-2，2308764c）

- 新增可显式选用的 `g1_d_jiuhuashan` 和四个标定相机类型。使用 `Assets/Robots/g1d_calib`，既有机器人配置不改。本次只合并源码，未安装资产或运行 GPU 仿真。

### 倒豆 Plus v2 发布和训练工具（2026-11-10）

- **2026-11-10 倒豆子 Plus v2 发布和二次训练的准备**（`chongzheng/datagen-beans-plus-v2-prep`）：用户定了数据集 `g1d_pour_beans_plus_v2_505`、平台 `beans_plus@v2` = v1 + v2、训练 v1 + v2 混合从 Plus 6k 热启动 4000 步（lr 5e-5 / warmup 0.05 / min 0.02，4 × 8）、`dsw-1` 直连拉取；步骤和命令在 `docs/beans-plus-v2-release-and-finetune.md`。新增 `cap_runs.py`（每个 folder 取 folder_target 条，给 export 做 symlink run）、`pull_dataset.py`（按 4 MB 分片 128 路 ssh 拉取、可续传、按 `sha256.json` 核对；单流写 OSS tar 并读回）；`g1d_train_dlc.py --init` 接受单个 `checkpoint_step_*.safetensors`。v1 tar 在 OSS 上 sha256 与 registry 一致，Plus / Narrow 6k checkpoint 与 OBS 一致。
  传输：`dsw-1:/root/.ssh/bp_v2_transfer`（新生成，别名 `/root/.ssh/bp_v2_ssh_config`）的公钥追加到 `5090-3`、`5090-6` 的 `authorized_keys`（注释 `dsw-1 bp-v2 dataset pull`，备份 `authorized_keys.bak-bpv2-20261110`）。慢在阿里云 NAT 到华为 EIP 的丢包，不是跳板；128 路 1 GB 176 s（6.1 MB/s），64 路只有 2.8 MB/s。当前 270 条导出成演练包 `g1d_pour_beans_plus_v2_pre270`（`5090-3:/data/robodojo-runs/bp-v2-exporttest-20261110/`），不登记、不发布。
  ModelScope（09:40）：`dsw-1` 登录的是 `ChongZheng`，`5090-3` 还没登录；私有仓 `ChongZheng/g1d_pour_beans_plus_v2_505` 已建（测试文件已删）；`dsw-1` 上传 27.8 MB/s，下载单流 3.0 MB/s、16 路 Range 41.7 MB/s；`5090-3` 上传待登录后测。端到端估计见文档「传输实测」。
  导出改到 Slurm（10:00 后）：`/shared/home/chongzheng/envs/robodojo-export`（Python 3.11，lerobot 0.4.4、torch cpu）和 `envs/modelscope`（1.40.3）；CPU 作业 234 重跑 6 条 export / audit / 质检视频全过，和 `5090-3` 的导出数据、视频逐字节相同；集群 ModelScope 10:17 已登录 ChongZheng，1 GB 上传登录机 24.9 MB/s、计算节点 27.6 MB/s（测试文件已删），15.8 GB 约 11 min；采满后到数据就绪约 3 h。`5090-3` 留作备用。
  验证：OBS 6 条 export / audit / OpenWAM 转换 / qc_publish；270 条经 `cap_runs.py` 后 `export.select` 通过；`test_datagen.py`、`test_g1d_train_dlc.py`、ruff。没提交训练、没发布、平台只读。
  遗留：Slurm 补采的 batch 必须仍是 `ad0ae5b` 且不带 `--expert`，否则 export 拒绝混合；`dsw-1` 重建会丢 `/root/.ssh/bp_v2_transfer`，要重新生成并替换两台上的那一行。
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

### 数据扫描收尾与 LeRobot 统计（PR #202）

- **2026-11-09 ds_scan 归档挂起和 LeRobot 目录条数**（`cursor/ds-scan-hang-and-parquet-00d5`）：`r|` 在结束标记处停读且不关外部 gzip 管道，看门狗先停，`wait()` 与 `gzip -dc` 的 `pipe_write` 对死。现关闭读端并在 `DS_SCAN_CLEANUP`（默认 15s）内回收；完整 tar 的 SIGPIPE / gzip exit 2 保留单元，截断和 gzip exit 1 仍写 `.failed`。目录 parquet 在 LeRobot 树上按 `episode_index`（否则用对得上的 info.json）计条数，帧数只算 data 行；步长不稳或与 fps 冲突则时长留空。其他格式和已有单元 JSON 的算法不变。
  - 验证：`pytest scripts/datasets/test_ds_scan.py test_ds_apply.py` 16 passed；`ruff check` 与 `ruff format --check`。生产 `/root/ds_scan.py` 与仓库当时文件 sha256 `cfe89159be4ffae67d43ebfc61f127f286881bbe2b48116bb342b8af1c91e581` 相同。没上机器、没改数据集。
  - 遗留：部署要同时换 `ds_scan.py` 和 `ds_report.py`。292 个已完成归档单元不用删；so101 那次 dir 单元没有 `role`，不删会继续按「一文件一条」汇总。`units/*.json` 仍匹配不到以点开头的单元名（扫描根上的文件）。

### G1-D 四只灵巧手照图搭积木（2026-11-06，`chongzheng/g1d-dexhand-blocks`）

- **用户要求**：用 Wuji Hand2.2 / 2.1、Sharpa Wave、Inspire RH56DFTP 跑现有任务 `g1d_build_block_pattern`，把 Dex1 专家（`scripts/g1d/scripted_demo.py` `block_pattern_actions`）改给灵巧手，复用 PR #181；用任务自己的办公室场景；判据是任务自己的 `run_reward`，`pattern_built_v2` 顺带看；指尖精确捏取，**四只手都是厂商尺寸，不缩放**；每只手约 6 回合，每只手最多约 5 轮修改，做不到要说明哪一步失败。
- **新增 / 改动**：
  - `env_cfg/g1d_office_<hand>.yml` + `env_cfg/robot/g1d_office_<hand>.yml`（四只手各一对，场景、站位同 Dex1 的 `g1d` 办公室配置，`_robot_info.json` 加四条）。
  - `scripts/dexhands/block_pattern_demo.py`：`PinchRobot` / `PinchArm` 接到 `scripted_demo` 的钩子（`make_arm`、`opening`、`grip_z`、`closing`、`holding`、`yaw_off`）。每只手在 `PINCH` 里给拇指、食指、中指指尖连杆，合拢 / 张开关节角，接近方向，捏点离桌面高度 `low`，指尖坐标系到指腹的余量 `pad`。`geometry()` 用 URDF FK 在 g（0 合拢、1 张开）上采样：合拢方向、按较近的那根手指算的开口（Wuji/Sharpa 食指比中指近 10–15 mm）、捏点；开度 = 积木宽 + `pad` + `GRASP_CLEAR`。IK 每个动作精确求解（含 URDF 与仿真末端约 35 mm / 2° 的基座修正）、肩滚内收限 `SHOULDER_IN`；从上一条命令求不到（> 3 mm）时再从「名义姿态」拉一次并取残差小的（`IK_TOL`、`IK_PULL`、`NOMINAL`：多起点求放置偏航下 (±0.16, −0.40, 0.835) 处、离初始姿态最近的解）。`yaw_off` 在放置时按积木在手里转了多少（按其对称周期取模）把手转回来。
  - `scripts/g1d/scripted_demo.py`：`Robot.yaw_off` 钩子（默认 0，Dex1 平夹爪会把积木摆正，行为不变）。
  - `g1d_dexhands.py`：`hand_limits()` / `hand_openness()`；`validate_hand_position` 改调 `DexHandTargets.hand_limits(self)`（`test_four_hand_targets.py` 用 SimpleNamespace）。`func_parser.py` 的 `is_all_gripper_open` 认灵巧手开度；`plugins/g1d_build_block_pattern.py` 相应改动。
- **第一轮结果**（11-06 下午，seed 70）：Wuji 2.2、2.1 各 tower、ell 过任务判据（v2 不过），Sharpa、Inspire 0。Inspire 右手物理发散的根因与修复见下一条。
- **Inspire 发散根因（11-06 下午）**：从动关节靠刚性联动约束，限位恰好是主动范围的联动像（1.5238 × 1.05 = 1.6），手指合到上限时三条约束同时生效，一次冲击就数值发散。`env/robot_manager/robot_config/g1d_inspire_rh56dftp.py` 把从动限位放宽 `FOLLOWER_LIMIT_MARGIN`（0.05 rad），不改模型尺寸和资产。右手拇指零位与左手镜像差（摆动 −0.311、弯曲 −0.125 rad，网格 FK 拟合后差 ≤ 1.3 mm），专家用 `Pinch.right` 补偿；**进资产库前**要对照厂商右手 URDF / 实机核对，`inspire_contract.angle_set_to_rad` 没动。Inspire 接触时 1.5–4 s/步（64 / 8 次求解迭代），和发散无关。
- **第二轮改动（11-06 晚）**：
  - 够靠身体的积木（y −0.46 … −0.53，机器人根部 y −0.73）：离线 URDF IK（`/tmp/dexblk/reach*.py`，本机）在积木摆放范围上，只按 `block_patterns.grip_yaw` 选偏航时 Inspire 靠身体那几排只有 44% 够得到、Wuji 67–83%；方块换成另外三个 90° 偏航后三只手 100%。降升降、腰前倾、腰转都没明显帮助（升降 ≥ 0.1 更差），手转 180° 更差。`PinchRobot.pick` 改成在同样能抓的偏航里（方块每 90°、圆柱任意、其余 180°）选 IK 在抓取点和抬起点都够得到、离首选最近的一个（`PinchArm.reach_error`）。仿真：Inspire house block_0（y −0.463）、tower block_2（y −0.481）、steps block_1（y −0.52）都捏起了（以前够不到）。
  - Wuji 到 y ≈ −0.52 的方块时肩偏航被身体挡住（左 −0.39 … −0.48、右 +0.24 … +0.31 rad 停住，比指令差 0.1–0.25，手下不去；`TRACE` 关节轨迹）。`Pinch.shoulder_yaw_in`（Wuji 0.45 rad）限制 IK 的内收；离线这样仍全部够得到。之后左手 y −0.521 能捏起，右手 y −0.524 仍停在 +0.24（上限还不够紧，收到 0.25 离线会丢 10–25% 的位置，没做）。
  - 上层积木抬高：Inspire tower 第三块抬起后（底面 0.765）低于下面两块的顶（0.775），搬过去时手撞上积木堆、肩横滚停在 +0.75（指令 +0.34），积木掉了。`pick` 把要放到上层的积木多抬该层高度。**副作用**：Inspire 第二块抬到 0.82 时在手里滑 5 cm，落点从 4 mm 变成 65 mm；Wuji 不受影响。要么只对第三层以上抬高，要么先解决 Inspire 握得松。
  - Sharpa 宽张开：网格上联合拟合合拢 / 张开姿态（`/tmp/dexblk/sharpa_both.py`）能做到张开时指腹相距 45 mm、方块上方不压，但仿真里食指和中指张在方块两侧（±19 mm，方块 ±15），合拢时从两边滑过、碰不到；加上指尖必须在面内的约束后拟合不收敛（代价 0.04），改展收关节会同时改合拢方向。超过轮数上限，**保留原姿态**（失败方式不变：手指先压到方块顶）。
  - Wuji 扁积木 / 三棱柱：调试记录（`dbg_patch.py`）显示合拢时拇指停在面外 10 mm、食指压在面上、积木被推 7 mm；离线网格接触（`/tmp/dexblk/wcontact*.py`）里手指先碰到的都是积木顶棱（z ≈ +7 mm），捏点降 3 mm 或手指 60–90° 朝下都一样。没有改，仍捏不起。立柱（gate）没来得及做。
  - yaw：没改；这轮成功回合最后一帧 yaw 6–9°（v2 限 10°），Wuji 2.2 tower 的 v2 是 xy 13 mm 没过。
- **第二轮结果**（seed 70，本提交代码，`5090-6:/data/robodojo-runs/dexhand-blocks-20261106/eval_result/.../70_scripted/2026-11-06_21-54-15` … `22-26-51`，对应表 `logs/v2_runs_dirs.txt`；视频 `/tmp/wuji-grasp/blocks/<hand>/<pattern>_<success|fail>_<view>_v2.mp4`、拼图 `/tmp/wuji-grasp/blocks/mosaic_last_frame_v2.png`，本机）：
  - Wuji 2.2：tower ✓（v2 ✗，xy 13 mm）、ell ✓✓；house、bridge 卡在扁积木 / 三棱柱 / 小三棱柱捏不起；gate 两根立柱都没抬起；steps 右手 y −0.524 的方块捏不起。
  - Wuji 2.1：tower ✓✓、ell ✓✓；steps 六块都捏起，最后 xy 19 mm 不过；house、bridge、gate 同 Wuji 2.2。
  - Sharpa：0，几乎每块都没抬起（手指压在方块顶）。
  - Inspire：0。靠身体的方块能捏起，但第二块起滑落（见上抬高副作用），ell、bridge、steps 一些方块没抬起；gate 立柱没抬起。
- **对照实验（11-09，用户问「主要是方块太小吗」）**：本分支 `7a16f97d` 代码，`5090-6` GPU 1–4，隔离目录 `/data/robodojo-runs/dexhand-blocks-ctrl-20261109/`（`git archive` 的干净代码，`Assets` 硬链接自 11-06 目录，`XPolicyLab` 软链接；运行目录里的 `scale_patch.py` 给 `block_patterns.py` 加 `BLOCK_SCALE` 环境变量，`SIZES`、`ARCH_OPENING`、图案块的 x / 底高都乘它，不设就和原代码一样；`scale_layouts.py` + `separate.py` 把布局 0 1 2 3 4 6 复制成 12–17：所有积木含干扰块 `scale` 1.5、底面贴桌、xy / 偏航 / 质量不变，旋转矩形间隙 < 5 mm 的推开，只有 bridge 一对真重叠 7.8 mm、各推 7 mm；`queue.sh` / `launch.py` / `launch2.py` 按卡排队，启动加锁隔 10 s 免得运行编号撞秒；`summ2.py` → `logs/summary.txt`、`by_shape.py` → `logs/by_shape.txt`）。seed 70，一图案一回合；原尺寸灵巧手用上面第二轮的结果。
  - Dex1 夹爪（`scripted_demo.py --env_cfg_type g1d`）：原尺寸 6/6，26 块全部捏起、落点 ≤ 3 mm；1.5 倍 5/6，26/26 捏起，bridge 不过（积木间隙从约 21 mm 缩到 5 mm，拱两侧的方块被挤偏 24–25 mm）。场景、图案、搭建顺序本身没问题；Dex1 能捏到 y −0.48 的方块，所以灵巧手够不到靠身体的积木是手腕 / 手长的问题，不是 G1-D 手臂。
  - 灵巧手 1.5 倍（任务判据）：Wuji 2.2 1/6（ell，v2 也过）、Wuji 2.1 1/6（ell，v2 也过）、Inspire 0/6、Sharpa 0/6（bridge 写这条时还没跑到步数上限，5 块都没抬起）。tower 两只 Wuji 都是三块落点 ≤ 13 mm、高度 0 误差，但顶上的方块在手里滚了 90°，判据按物体朝上轴算倾斜 90° 判失败（方块外观一样，判据对正方体偏严，没改）。
  - 捏起率按形状（原尺寸 → 1.5 倍）：Wuji 2.2 方块 15/17 → 16/17、立柱 1/3 → 1/3、扁积木（plank / short_plank）0/3 → 0/3、三棱柱 0/2 → 0/2；Wuji 2.1 方块 17/17 → 15/17、立柱 1/3 → 1/3、扁积木 0/3 → 1/3；Inspire 方块 10/17 → 7/17、立柱 0/3 → 0/3；Sharpa 全部约 0。放大既没让扁积木、三棱柱、立柱变得能捏，也没让 Sharpa 的手指不压方块顶：**主要限制是灵巧手专家的捏法（顶部开环指尖捏、手指先碰顶棱、两点接触扭矩小）和 Sharpa / Inspire 的张开姿态，不是积木尺寸**。
  - 视频（本机）`/tmp/dexctrl/videos/`：`dex1_1.5x_{tower_success,bridge_fail}_head.mp4`、`wuji2.2_1.5x_{ell_success,house_fail,tower_fail}.mp4`。两次启动失败（`XPolicyLab` 空目录、`PYTHONPATH` 少 `XPolicyLab`、布局号须连续）的日志在 `logs/failed_*`。
- **验证**：`5090-6` GPU 1–7（每卡 ≤ 4 个仿真进程，先看 `nvidia-smi`、`df -h /data` 39 GB 余量），隔离目录 `/data/robodojo-runs/dexhand-blocks-20261106/`（`Assets` 是只读拷贝；`L.sh TAG GPU HAND LAYOUT`、`wave.sh`；`blow_patch.py`、`dbg_patch.py` 只在运行目录）。本机 `bash scripts/check.sh`。
- **还不是**：每个图案只有 seed 70 一回合，没跑第二个 seed；手的摩擦、力矩上限是四手核验里的仿真候选值；没登记平台、没进共享库。
- **下一步**（对照实验后不再考虑放大积木）：Wuji 扁积木 / 三棱柱要换抓法（侧捏或先推到桌边），立柱要捏得更低；Wuji 右肩偏航上限更紧或改成按位置的约束；上层抬高只用于第三层以上，Inspire 握紧；Sharpa 要么换三指包抓，要么分开拟合食指 / 中指各自在面内的姿态；Inspire 右拇指零位核对后进资产库。

### G1-D 四只灵巧手深圳实验室抓杯子（2026-11-05，`chongzheng/g1d-wuji-cup-grasp`，PR #181）

- **用户要求**：先试 G1D · Wuji Hand2.2 在深圳实验室抓杯子，再「其他 3 只手也要」（Wuji Hand2.1、Sharpa Wave、Inspire RH56DFTP）：同样 6 个布局、同样判据和视频，每只手按自己的手定义手指合拢、抓握点和拇指动作，不能把 Wuji 2.2 的 6/6 弄坏。之前没人做过灵巧手的任务环境试验（四手核验只有夹具和自由物体，见 `scripts/dexhands/FOUR_HAND_VALIDATION.md`），已有脚本专家都是 Dex1 两指夹爪的单开度。
- **复用**：任务 `g1d_general_pickup`（判据 `is_lift(target, 0.1)`，240 步），场景、站位、布局命名空间都是 `g1d_shenzhen_lab` 的；IK、插值和特权位姿用 `scripts/g1d/scripted_demo.py` 的 `Arm` / `waypoints` / `Robot.object`。`Arm` 加了类属性 `REACH`（末端连杆到抓握点，默认仍是 Dex1 的 `[PAD_REACH, 0, 0]`），Dex1 专家行为不变。
- **新增**：
  - `env_cfg/g1d_shenzhen_lab_<hand>.yml` + `env_cfg/robot/g1d_shenzhen_lab_<hand>.yml`（四只手各一对；`robot_name` 是对应的 `g1d_<hand>`，深圳的升降 0.07 m，相机 `g1d_dexhands_camera`，Inspire 用 `g1d_inspire_sim`），`_robot_info.json` 四条（手的维度 Wuji 20、Sharpa 22、Inspire 6）。
  - `scripts/dexhands/cup_grasp_demo.py`：`layout SRC DST` 把一份倒水布局里的水杯（`Real2Sim/Rigid/water_cup/00000`，73 mm × 118 mm，165 g）单独拿出来、标成 `target`；其余是专家：按杯子在哪侧选手，拇指朝上、掌心对着杯轴、手指朝前，从外侧 7 cm 处平移进来，四指超过接触（按力矩上限停在杯上）包住杯子前侧，拇指压在靠手腕一侧的杯壁上，再抬 15 cm。`HANDS` 按 `robot.asset_name` 给每只手在左手末端连杆坐标系里的手指方向、掌心法向、拇指方向、掌面点和开 / 预张开 / 合拢关节角（右手在 y 上镜像，四只手的 URDF 都是这样，FK 核过），`side_grasp` 由此算手的世界朝向和抓握点；Wuji 2.2 的朝向、抓握点、关节角和改之前逐位一致。几何来自 `robot.urdf` FK 和网格包围盒：Wuji（`l_mount`）手指 −z、掌心 −y、拇指 +x；Sharpa（`left_hand_flange`）手指 +z（指根 0.13 m）、掌心 +x、拇指 −y；Inspire（`left_inspire_base_link`，手本体在 y 上偏 0.1 m）手指 +z（指根 0.045 m、指尖 0.13 m）、掌心 −y、拇指 −x，右手拇指关节名不同（`right_thumb_1` 是摆动、`right_thumb_2` 是弯曲，下限 0.035），但主动关节顺序相同。
  - 关节角：Sharpa 拇指预张开 `[0, −0.34, 1.39, −0.33, 1.74]`（指尖在杯后 6 mm、杯口上方），合拢 `[0.86, −0.34, 1.22, −0.27, 1.5]`（FK：指尖压进杯壁 6 mm、抓握线上 2 cm），**先合拇指 15 步再合四指**（`thumb_first`）；Inspire 预张开拇指摆到掌下（摆动 1.0），合拢四指 1.2、拇指弯曲 0.6。目标都在模型契约的限位内（Sharpa 第一次超了 IP 1.75 > 1.7453 等，被 `validate_hand_position` 拒）。
  - 抬起改成**升降柱抬 15 cm、手臂关节保持抓握时的值**（四只手都这样，原来是手臂 IK 抬）。
- **够不到是第一次失败的原因**：第一次（手放平、升降 0.07）0/1，接近点跟踪差 7–8 cm，侧推时把杯子碰倒。离线 URDF IK：0.75 m 桌面上手放平够不到杯子中部（差 5–8 cm、18–30°）；升降降到 0、腰前倾 0.25 rad 后四只手在左右两侧的悬停、起点、抓握、抬起位姿都 0 mm / 0°，靠身体的布局 2、4 合拢后的位置也够得到，关节离限位都有余量。专家在悬停那 60 步里把 `lift_joint_state` 从 0.07 降到 0、`waist_joint_state` 俯仰到 0.25。
- **迭代**（每只手都先跑布局 0 再跑 1–5）：Wuji 2.1 用 Wuji 2.2 的参数，第一次 6/6。Sharpa 第一次 5/6：布局 5（杯子在正中）合拢时长手指把杯子往手腕推 10 cm，绕拇指（只碰在杯口附近）翻倒；改成拇指先压低、压进杯壁后该布局成功，合拢时杯子只被拉 1 cm（Wuji 4.7 cm）。Inspire 第一次 5/6：布局 2（离身体最近）抬起 2 cm 后手臂 IK 跟踪突然差 10–30 cm / 24–88°，杯子被甩到地上（布局 4 也出现过但杯子仍过了 10 cm）；只改成升降柱抬、IK 继续跟踪也一样失败，抬起时关节保持才成功（Inspire 手指力矩上限 1 N·m、目标领先实测最多 0.05 rad，握得松，杯子在手里一滑，IK 跟着测量位姿就把手甩开）。
- **验证**：`5090-6` GPU 0、2、3（每卡不超过 4 个仿真进程），隔离目录 `/data/robodojo-runs/wuji-cup-grasp-20261105/`（代码是本分支；`Assets/` 只有 `Room/real_scene5`、`Robots/g1d`、`Object/Real2Sim/Rigid/water_cup/00000` 从 `5090-2` 共享库只读拷来，`Robots/g1d_{wuji_hand2_2,wuji_hand2_1,sharpa_wave,inspire_rh56dftp}` 来自 `5090-2:/data/robodojo-runs/embodiment-render-four-hands-20261104/Assets`（不含 `usd/`）；`Material` 等硬链接自 `blocks-expand-20261102-114417`）。布局在 `Assets/Eval_Layout/RoboDojo/g1d_shenzhen_lab/50/g1d_general_pickup_{0..5}.json`，取自共享库 seed 0 倒水布局 0、30、37、5、28、41（左 3、右 3，前后 29–39 cm）。最终代码 `run_h.sh GPU TAG HAND 6 0,1,2,3,4,5`（日志 `logs/final_*.log`），`eval_result/RoboDojo/g1d_general_pickup/scripted_demo/g1d_shenzhen_lab/50_scripted/` 下 Wuji 2.2 `2026-11-05_19-25-31`、Wuji 2.1 `19-25-46`、Sharpa `19-26-01`、Inspire `19-26-16`，都是 6/6、`eval_time` 6，每回合 3 路视频（`cam_head`、`cam_head_right`、`cam_third`）。迭代中的日志 `logs/{try*,w21_*,sharpa_*,insp_*,w22_v*}.log`。本机视频 `/tmp/wuji-grasp/<hand>/`。本机 `bash scripts/check.sh`（uv 临时环境，四手资产链为 `./Assets`）279 passed、4 skipped、82 subtests passed（最终 GPU 运行用的文件和提交的只差 `ruff format` 换行和一行注释）。
- **还不是**：Wuji 和 Inspire 合拢时仍把杯子往机器人方向拉 4–5 cm，抬起时杯子在手里有倾斜；抬起靠升降柱（速度上限每级 0.05 m/s，跟踪落后 4–8 cm，回合在 200–210 步成功，离 240 步不多）。没测重杯、装水、别的杯型或带把杯；手和腕的安装、摩擦、力矩上限都是四手核验里的仿真候选值，不是实测；升降降到 0、腰前倾、升降柱抬起都是仿真里的选择，真机站位和安全没核实。布局只在运行目录，没装共享库、没进平台。
- **下一步**：要做成数据或评测，先在平台登记任务（灵巧手版的抓杯 / 拾取），布局按 `build_asset.py` 生成并走资产库；专家加按实测杯位修正、换别的杯子；需要 `datagen` 采集时 CONTRACT 还没有灵巧手动作（7+20 / 22 / 6 维）的格式。

### RSI 终评与发布工具（PR #200）

- **2026-11-09 RSI 分支整理**（`chongzheng/rsi-openwam-start`，本 PR）：RSI 终评和发布工具合进 `main`：`rsi_final.py`、`rsi_release.py`、`rsi_oss_copy.sh`、`upload.py --token-file`、`rsi/train_selection.json`（v0.12 训练挑选）、`rsi/official_frames.json`、registry 里第 1–4 轮 8 条发布。终评结论：M_4 21.9 对 M_0 21.1，配对 +0.8 [-1.9, +3.5] 不显著，RSI 到此结束。该线 10-29 至 11-02 的记录补进 `docs/history/handoff/2026-10-27_2026-11-02.md` 末尾。另把三个 RSI 专家分支合成 `chongzheng/rsi-x5-experts`、毛巾分支开成 draft #199（见「进行中」）。
  - 验证：`bash scripts/check.sh`（见 PR）；冲突按两边都留（`rsi/AGENTS.md`）、分支版本（`upload.py` 多跳过 `.cache`）、按名并集（`registry.json`）解决。

### G1-D 手腕螺丝、黑色塑料改光滑（2026-11-05 下午，`chongzheng/robot-g1d-arm-finish`）

- **起因**：用户拿真机头部画面（倒豆 ep134）对比，指出手臂上有螺丝 / 螺丝孔，真机黑色塑料有反光，仿真像磨砂。
- **定位**：官方网格（每个手臂连杆 2–8 千个三角形）没有任何孔或螺丝。从 `dsw-1:/mnt/data/datasets/G1D-自采数据/G1D-PourBeansEps380` 取 ep134 头部视频第 225 帧和同帧关节状态，仿真用同样的手臂关节、从 `d435_link` 渲染头部视角并给连杆上色，对出用户圈的两处都是**手腕**：腕偏航连杆（`wrist_yaw_link`）的椭圆形电机盖，和腕俯仰连杆（`wrist_pitch_link`）绕偏航轴的圆形法兰（上一圈螺丝）。头部相机在两只手腕连杆坐标系里都在 +z 一侧，所以只做了 +z 面；没拍到的面不加。
- **改动**：`_g1d_trim.py` 新增 `SCREWS` 和 `screw_mesh`：每个位置沿 −z 射线落到连杆自己的网格上，按该处法线叠三层小圆片（只用于显示，`SCREW_PARTS`）：孔缝（整个孔径，哑光黑，高出表面 0.2 mm）、内六角螺丝头（孔径的 0.65，亮面钢 `SCREW_STEEL` 金属度 1、粗糙度 0.2，边缘法线外倾做出圆顶高光，0.4 mm）、六角槽（0.3，哑光黑，0.5 mm）。用户 11-05 指出只画黑孔不对：真机孔里有螺丝、会反光。两只手：俯仰连杆法兰上半径 19.5 mm 一圈 10 颗（被偏航连杆盖住的那几颗自然被挡住）；偏航电机盖：左手绕轴 4 个孔，菱形（沿盖子长轴一前一后、两侧各一，离轴 7.5 mm；起初误做成正方形，用户指出），右手盖子朝夹爪一端 2 颗 + 轴心 1 颗（两只手画面里看到的就不一样）。位置按 640×480 画面估计，误差约 1 mm。孔径：左手盖子 Ø4.4 mm、法兰 Ø3.4 mm、右手盖子 Ø3.2 mm（用户 11-05 觉得偏小，以法兰螺丝圈半径 19.5 mm 为标尺量同视角真机画面后加大；真机螺丝头沉在孔里，远看整孔发黑，所以螺丝头只占孔径 0.65）。`g1d.py`：取连杆三角形抽成 `_link_triangles`，建网格抽成 `_add_mesh`。
- **材质**：`MATERIALS["black"]` 粗糙度 0.8 → 0.3（夹爪、腰部、头部、前臂黑环、肘端盖）；新增 `rubber`（0.85）给轮子、防撞条、面板窗口、螺丝孔缝和六角槽。**改变了 G1-D 所有仿真画面的外观**（已有数据是磨砂黑时采的）。
- **验证**：`test_g1d_body.py` 新增螺丝一项（真实 STL：每个位置都落在连杆上、在 +z 面而不是侧壁、高度在连杆内），本机 `check.sh` 280 passed、4 skipped。`5090-2` GPU 2 隔离目录 `/data/robodojo-runs/embodiment-render-arm-finish-20261105/`（`headview.py`、`wristview.py` 是运行目录里的临时脚本，没入库：前者按真机状态渲头部视角，后者渲手腕特写和连杆上色）：和真机第 225 帧对比，两只手腕螺丝位置一致；沿腕偏航连杆 +z 轴的特写里能看到孔缝、带高光的螺丝头和六角槽（改成螺丝后 `check.sh` 280 passed）；同时重渲 `g1d` 和四只灵巧手的封面，已 `r2s publish …/out real2sim/embodiments`（平台仿真要等合并后 `r2s deploy` 才用上新外观）。
- **封面（11-05 傍晚，`b8a42f94`）**：同一隔离目录 GPU 2 重渲并 `r2s publish …/out real2sim/embodiments` 发布了 7 个：`g1d`、`g1d_mobile`（第一次离地）、`g1d_aurora_lite_ws`、四只灵巧手。运行目录的 `Assets/` 改成本地目录：`Robots/g1d` 从共享库实拷，`g1d_mobile_dex1.urdf` 用 `build_asset.mobile_urdf()` 从其中的 `g1d_dex1.urdf` 生成，`Robots/g1d_aurora_lite_ws` 用 `xense_gripper/install_asset.py` 从仓库装，四只手软链接到四手运行目录。没动 `g1d_aurora_upper`、`g1_d_jiuhuashan`（仓库没有配置，封面是同事自己的）。
  - 注意：`embodiment-render-four-hands-20261104/Assets/Robots/g1d` 是指向**共享库**的软链接；本次误把 `g1d_mobile_dex1.urdf` 写进了共享库 `Robots/g1d/`，一分钟内删掉，其余文件未变。
- **注意**：近距离特写要把相机近裁剪设小（USD 相机默认近裁剪 1 m，0.3 m 外的东西全被裁掉；之前肘部特写一直是空白就是这个原因）。
- **没做**：肩、肘、前臂上的螺丝（画面里看不清）；手腕 −z 面；镜像副本（`real_scene3_lab/build_scene.py` 等）没同步。

- **2026-11-09/10 Slurm 集群收尾和端到端测试**（`chongzheng/cluster-slurm-e2e-1110`，整合 `chongzheng/cluster-slurm-pilot` 在 #185 之后的提交；逐条细节在 `docs/history/handoff/2026-11-03_2026-11-08.md`「Slurm 试点集群」）：11-09 统一卡池、移出 5090-15、只许密钥登录、用户只能登 5090-10、Apptainer 镜像（`rimg`）和自建镜像、只读看板和 PAI-DLC 看板、渲染设备 0666。11-10 用 demo 账号测：单机和双机 8/16 卡 torchrun（sbatch、rjob）、LIBERO（MuJoCo EGL，宿主和容器）、RoboTwin（SAPIEN Vulkan + 自编 cuRobo 0.7.8，采 2 条）、OpenWAM 策略服务跨节点连通、作业数组、纯 CPU 作业、`rdev` 终端 / Jupyter、Miniforge、`rjob --code --input --output --image`；RoboDojo/Isaac 由倒豆子采集覆盖。
  修复（都已部署）：`/etc/hosts` 的 127.0.1.1 让多机 c10d 汇合卡死；PyTorch 2.7.1 自带 NCCL 2.26.2 all-reduce 必崩（文档改推 2.8/2.9）；节点缺 python3-venv；rjob 多参数命令里 `$RANK` 不展开（改为拒绝）；rjob 作业步骤只有 2 线程；纯 CPU 作业不写 `--mem` 时占整台内存（`job_submit.lua` 补每线程 5333 MB）；新用户第一个带 OBS 的 rjob 失败（obsutil 首次运行，重试一次）；容器里看不到 NVIDIA Vulkan（ICD 链到 `/usr/share/vulkan`）；PyTorch 镜像缺渲染库（新 sim-base 镜像）；节点没有 nvcc（`/shared/opt/cuda-12.8`）；`rdev` 无终端时的 `--pty` 报错。实测数字和根因在 `scripts/cluster/README.md`。
  验证：job 号和日志在 `5090-10:/shared/home/demo/t/`（双机 16 卡 all-reduce 3.2–3.5 GB/s、DDP 每卡约单机一半）；`test_cluster.py` 9 passed，ruff；`check.sh` 本机缺 `Assets/` 和 trimesh 的 17 个 dexhands / inspire 测试之外通过。
  遗留：demo 家目录的测试环境和 24 GB OpenWAM checkpoint 留着复测；OBS `Employee/demo/slurmtest/` 几百 KB 删不掉；跨机只有 25 Gbit/s 以太网。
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
| `2026-11-03_2026-11-08.md` | 倒豆子 Plus、办公室重建、平台拆仓 / 资产库 / 模型管理、数据集巡检、灵巧手、刚体豆、Slurm（含 11-09/10 的集群记录）、Sand3D、倒豆失败归因等 43 节 |
| `2026-10-27_2026-11-02.md` | 平台测试基准 / 评测 / 数据质检、积木任务和数据、红豆标定、倒半杯、毛巾、RSI 协议等 90 节 |
| `2026-10-20_2026-10-26.md` | 平台登记向导、深圳实验室、G1-D 桌面 / 移动版、夹爪、RSI 资产、Motus 评测等 42 节 |
| `2026-10-13_2026-10-19.md` | 流水线规范化、办公室量杯倒豆数据等 3 节 |
| `sessions.md` | 各会话分支的一行摘要（原文件开头） |
| `timeline.md` | 10-13 至 11-02 按天的简短历史 |
| `status-snapshot-2026-11-08.md` | 精简前的「项目状态」「剩余事项与风险」「下一会话」原文 |

更早的逐次实验细节：`git show 4fb9290:HANDOFF.md`。
