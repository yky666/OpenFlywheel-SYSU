# HANDOFF 快照：精简前的项目状态、剩余事项、下一会话（2026-11-08）

`HANDOFF.md` 精简前这三节的原文，其中不少条目已过时；当前状态以 `HANDOFF.md` 为准。

## 项目状态

- **机器人** G1-D + Dex1-1（带相机版夹爪）：两条 7 自由度手臂加两指夹爪，关节角控制，30 Hz。分两个版本（对应官方标准版 / 旗舰版）：桌面版 `g1d` 底盘固定，腰（`waist_joint_state`）和升降（`lift_joint_state`）是可选动作键，不发就保持；移动版 `g1d_mobile` 再加差速底盘 `base_velocity` [vx, vyaw]，不发就停车。已有数据和策略都只用 16 维手臂 + 夹爪，不受影响。细节见 README「机器人本体」和 CONTRACT「观测与动作」。
  - 头部用双目的左眼 `cam_head`（棋盘格标定 fx≈279.5，宇树合同外参），两个腕部相机 fx≈314；投影到真机画面核对过（误差 0.4–3.6 px）。
  - 关节驱动参数（刚度 4400、阻尼 40）和夹爪力是拍定的，没做系统辨识。夹爪从 10-21 起改为每指刚度 3.6e4 N/m、上限 55 N，是按真机 kp 估算的（见「剩余事项」），之前是 1e4 和 20 N；官方规格（零售商转载）是 5–120 N 可调。开合速度从 10-23 起限到每指 0.064 m/s（真机遥操作数据的合爪速度；之前是 URDF 的 0.2 m/s，即 Dex1-1 最快档）。两项在 10-27 一起合进 `main`（PR #24、#26）。仿真里能读到夹持力：`obs["gripper_force"]`（指垫 ContactSensor，单位 N，不进数据集）。同事（heming1218-hub）的相机 + 动作标定工具包 V2 在 `scripts/g1d/calib_toolkit/`，他标定的九华山机上色 URDF（参数 `sq382j`）在 `real2sim/robot/g1d_calibrated_colored/`，都是原样解压、还没接入；原 zip 在 GitHub Release（`real2sim/ARCHIVES.md`）。
  - 构建：`python scripts/g1d/build_asset.py`（读 `real2sim/robot/g1d_v4`）。下载官方资产后先跑一次 `utils/update_embodiment_config_path.py`。
- **场景**（`real2sim/scenes/`）：env 配置 `g1d` 是办公室，`g1d_counter` 是吧台（移动版 `g1d_counter_mobile` 加了左侧客区；10-28 起过道里有高吧台和绿色岛台，见「最近任务」第一节），`g1d_lab` 是公司实验室，`g1d_school` 是学校实验室绿幕桌，`g1d_shenzhen_lab` 是深圳实验室办公桌。前三个从照片拟合，尺度靠先验；学校的来自同事用真机相机画面拟合的 MuJoCo 孪生；深圳实验室是第一个按平台登记、用卷尺定尺度的场景（卷尺三项通过，站位和叠图待做），10-27 起按房间全景补成整层房间。其余都没有卷尺实测，都没有机器人相机叠图。状态汇总：`python scripts/scenes/acceptance.py`（按机器人相机和现场记录的口径，目前全部 pending）。10-30 起办公室、吧台、上海实验室、深圳实验室有手机照片叠图（`scene_spec.json` 的 `photo_overlay`：上海 2.8 px、深圳 3.7 px、办公室 4.0 px（10-30 下午桌子重新拟合后，样本外）通过，吧台 9.1 px 不通过）和 RTX 照片对色（`lighting.photo_match`），办公室、吧台的灯光按对色改过，四个场景的共享库都和 `main` 一致。新场景先在数采平台登记（≥ 5 张照片 + 卷尺实测，写 `registration.json`），再按 `real2sim/scenes/SKILL.md` 交给 coding agent 建模。新场景先在数采平台「登记场景」（至少 5 张照片 + 卷尺实测，写 `real2sim/scenes/<场景>/registration.json`），再按 `real2sim/scenes/SKILL.md` 建模。
- **物体**：每件资产的来源和匹配程度看 `real2sim/ASSETS.md`。按数采平台的登记（`real2sim/objects/<id>/spec.json` + 照片）给实物建模，交给 coding agent 时按 `scripts/objects/SKILL.md`；平台物体页生成的「建模任务」文本第一行就指向它。
  - 量杯、塑料马克杯、红豆有实测尺寸和质量。量杯 `00002–00005`、马克杯 `00001–00005` 是估计的泛化变体。
  - 共享资产库缺 `measuring_cup`、`plastic_mug`，以及量杯任务的布局。
  - 学校的纸杯 `paper_cup/0000{0,1}`、纸盘 `paper_plate/0000{0,1,2}` 是孪生的拟合几何，没在平台登记，没有实测，未装共享库。平台上能看到它们（10-20 部署，见下面「数采平台」）。
  - 耳机充电盒 `airpods/00000`：第一件按 `scripts/objects/SKILL.md` 从平台登记建的物体，实测尺寸和质量，已装共享库。
  - 农夫山泉塑料瓶 `Clutter/plastic_bottle/00000` 和 5 个泛化变体：按平台登记建，带盖、贴图标签；另有能拧盖的 `Articulation/plastic_bottle/0000{0..5}`。都已装共享库（2026-10-23，见「最近任务」）。
  - 积木库 `Assets/Object/Blocks/`（不是孪生，平台资产库「积木库」`blocks`）：彩色实木积木 `Rigid/wood_block_*` 11 种形状 × 8 色 = 88 件（2026-10-31；每类 `00000` 原木色，`00001–00007` 漆色变体），按商品图建，正方体、大三棱柱、拱形用平台登记的实测值，其余标称 / 估计；另有图案卡 `block_pattern_card`、分拣卡 `block_sort_card`（10 张）、窄木托盘 `block_tray`。都已装共享库，`g1d_build_block_pattern` 和两个分拣任务在用。Sand3D 导入不写这个目录。
  - Sand3D 公开刚体（2026-11-08，`scripts/objects/sand3d.py`）：simready / articraft 的无关节桌面物体，输出 `Object/RoboDojo/Rigid/sand3d_<family>/`。估计质量和凸包，`runtime_ready` false；1389 件登记在平台「Sand3D」分组，967 件通过落地的已入资产库（release 13）。见 `real2sim/ASSETS.md`「Sand3D 公开刚体」。
  - 自建物体写的 `friction` 不生效：运行时只读 `physics.static_friction` 和 `dynamic_friction`。
  - 指令名称：每个物体和变体有一个大类名称（泛化名称，如 杯子 / cup）和中英文各 3 个从简到详的名称，写在 `scripts/objects/object_names.json`（3091 条），`object_names.py apply` 写进 `description.json` 的 `names`（`{"category": {...}, "en": [3], "zh": [3]}`），指令模板的 `<标签>` 从大类和这 3 个名称里取词。11-03 起表里有 2871 条，覆盖共享库 `Object/{Blocks,Real2Sim,RoboDojo}` 下全部 2860 件物体（另 11 件只在平台登记、没装库），`object_names.py missing <根目录>...` 检查覆盖；共享库写入待资产库审核（「最近任务」第一节）。平台物体卡片显示大类，详情列出全族名称。
- **任务和脚本专家**（`scripts/g1d/scripted_demo.py`）：
  - 拾取、叠块：三个场景 seed 0 都成功。
  - 杯对杯倒豆、量杯对倒：部分 seed 成功。
  - 壶倒杯：5.6 mm 的豆子会堵住 13 mm 的壶嘴。
  - 移动送杯 `g1d_deliver_cup_to_lounge`（`g1d_counter_mobile`）：10-24 seed 0 前 4 个布局 4/4；10-28 现在的 `main` 上只剩 2/4，布局 0、3 抓杯时杯子没被抬起，旧场景下也一样（见「最近任务」第一节）。
  - 冷水壶倒水再送杯 `g1d_pour_water_deliver_to_lounge`（`g1d_counter_mobile`）：seed 0 布局 0，10-28 带岛台的场景下重跑仍成功。
- **数据**：所有数据集登记在 `scripts/datagen/registry.json`。目前有 2 份办公室量杯全量倒豆数据，各 100 条，LeRobot v3.0，都是按旧的 legacy 格式导出的：
  - 固定朝向的一份，已上传 ModelScope 私有仓库；
  - 随机左右手、随机朝向、大范围位置的一份，也已上传 ModelScope 私有仓库（单独的仓库）。
- **数采平台** `src/real2sim_platform/`（页面名 BanzhiFlywheel，分「仿真平台」和「数据平台」两个板块；数据平台 11-02 前叫「数据集」，现在只有数据集目录一页，之后承载数据统计、质检、查询）：部署在 `5090-2`，经阿里云反向隧道对外访问。10-30 起由 `r2s`（`src/real2sim_platform/ops.sh`）管理：代码是只读 release `/opt/r2s-platform/current`，平台只写状态目录 `/data/r2s-platform/state/`，systemd `r2s-platform` 和 `r2s-platform-tunnel`，不再从 `/root/RoboDojo` 起、不再用 tmux。agent 怎么用见 `AGENTS.md`「Data Platform on `5090-2`」（「最近任务」第一节）。场景卡片封面是 RTX 渲染图，抽屉里有 3D 预览（见「最近历史」10-21）。**11-01 18:13 起拆分运行**（`src/real2sim_platform/SPLIT.md`）：公网 10081 是阿里云上的网关 `r2s-gateway`（页面、账号、key），`5090-2` 的 `r2s-platform` 只认网关签名（`platform.env` 的 `R2S_GATEWAY_SECRET`），隧道改绑阿里云 `127.0.0.1:18765`；数据集由 `dsw-1` 的 `data_service.py` 提供（隧道 `127.0.0.1:18766`）。仿真后端仍用 `r2s deploy`，网关和数据集后端用 `split.sh`。账号在网关上管理，`5090-2` 的 `users` 表停在 18:13（回滚用）。
- **服务器**：只用 `5090-2`（8×5090）。
  - 共享资产库：`/data/robodojo-assets/Assets`（10-20 整体迁来，39 GB）。11-03 起正本是 `dsw-1` 的长期资产库（`ASSET_STORE.md`）：新资产用读写 key `asset_client.py submit`，「资产 · 资产入库」审核通过后 `ssh 5090-2 r2s sync-assets`（定时器 10 分钟内也会同步）；平台只显示同步过来的已入库资产。目录仍可写，但直接改动不进平台、资产库出新版本时会被换回（原件留在 `.r2s_trash/`），删掉的已入库文件 10 分钟内补回。旧的备份在 `/data/robodojo-assets/backups/`。物体分两个库：`Object/RoboDojo/` 是官方的，`Object/Real2Sim/` 是自建孪生（10-28 起；RoboDojo 下留有指向它的软链接，见「最近任务」第一节）。运行目录的 `Assets/` 覆盖目录里，不改的部分直接从它软链接或拷贝。数采平台 10-30 起直接只读这个库；旧的元数据镜像 `/root/RoboDojo_assets/Assets` 不再用，可以删。
  - 每张卡最多 4 个仿真进程（每个约 6.6 GB，8 个会撑满 32 GB 卡死）；单进程时 GPU 大部分时间空等 CPU，4 个进程单卡吞吐约 3 倍（11-02，「最近任务」第一节）。
  - 仿真环境 `/root/miniconda3/envs/RoboDojo`；导出环境 `robodojo-lerobot`（lerobot 0.4.4，10-19 补装了 h5py 3.16，`pip -i` 用清华镜像）；上传环境 `/data/robodojo-runs/ms-venv`；运行目录在 `/data/robodojo-runs/`。

## 剩余事项与风险

- **同事的 G1-D 标定包**（`scripts/g1d/calib_toolkit/`、`real2sim/robot/g1d_calibrated_colored/`）只是原样入库：要不要让仿真里的 `g1d` 用 `sq382j` 标定（它标的是九华山那台机器）、相机内参是否替换、`build_asset.py` 是否改读标定版 URDF，都还没定。工具包脚本写死了主机、路径、端口（见包内 `docs/环境配置_zh.md`），要在本仓库跑先按那份文档改。同事以后的交付请直接发 Release 并登记 `real2sim/ARCHIVES.md`，不要网页上传 zip（`check.sh` 现在会拦）。
- **X5 随机布局**：
  - 官方资产只有 1 张 HDR，"背景随机"实际只随机亮度；
  - 灯光亮度倍数 0.5–1.5 加 HDR 1400 加平行光时有几帧明显过曝（桌面发白），默认范围要调低或按画面亮度筛；
  - 写死位置的任务（`play_tic_tac_toe`、`cover_blocks`、`press_by_number`、`swap_blocks`、两个传送带任务等）位置随机不起作用，只能换实例、外观和干扰物；
  - 生成的布局还没有专家能解（仓库里没有 X5 脚本专家），现在只能当评测集用；
  - 页面没在浏览器里验证，平台没部署。
- **上海实验室 v3**：已装共享库、平台预览已换；部署机检出快进后，平台的场景抽屉和材质库才会显示 v3 的检查结果和墙面材质。
- **真机模型的仿真评测**：Motus eps222 在上海实验室 0/20，原因还没拆开（起始姿态、仿真画面与真机差异、杯位分布都可能）。要继续，先试双臂下垂的真机起始姿态（`remote_policy.py` 目前不支持设起始姿态），再在同一批布局上跑脚本专家做对照。服务端重启见「最近任务」第一节。
- **真机模型的仿真评测**：eps380 对齐后灰杯回合能倒进一部分（见「最近任务」第一节），桌高仍不确定（0.775–0.865 m），需要现场实测；判据要改成"倒半杯"；`5090-6` 的 `motus380-8111` 还占着 GPU 2（20 GB），不用时 `tmux kill-session -t motus380-8111`。夹爪联动改了 G1-D 默认行为，已有数据是两指独立时采的，用新代码重采或回放时注意差别。

- **榜单基线**：10-22 16:35 停止，54 个任务只完成 6 个（见「最近任务」）；是否续跑等用户决定。续跑时 pi0.5 策略 + Isaac 同卡约 25 GB，一卡一组；OpenWAM 策略卡和仿真卡要分开。`/data` 剩约 192 GB（91%），另一会话的 `g1d_green_table/` 占 1.4 TB。官方榜单页面是 JS 渲染，没抓到公开分数，要和自测基线对照需手动查 robodojo-benchmark.com/LeaderBoard。dsw-4 根分区 100% 满（19 GB），训练数据和产出要放 `/mnt/data`。

- **G1-D 移动版**：
  - 共享资产库还没有 `g1d_mobile_dex1.urdf` 和 `Eval_Layout/RoboDojo/g1d_mobile/`，要在隔离目录跑完整的 `build_asset.py` 验证后，经用户同意再装；
  - 录制（`collect.py` 的 `state_keys`）、LeRobot 导出和 XPolicyLab 的 `_robot_info.json` 都只认 16 维，要采带身体自由度的数据，先定契约再改录制器和转换器；
  - 第一个用到底盘的任务是 `g1d_deliver_cup_to_lounge`（见「最近任务」第一节）；底盘撞桌、撞椅只靠领先量限幅，没有专门测；轮子只是外观，不转；
  - 客区尺度只来自「圆桌高 0.75 m」，吧台左木柱宽 1.0 m 是下限估计，椅子尺寸和 7 kg 都是估计；下次去现场按 `real_scene2_counter/PLAN.md`「需要实测的尺寸」第 5、6 项量；
  - 脚本专家的绕行只挑椅子空档，不做路径规划：路线上有别的障碍时会撞上。10-28 加了岛台后，靠的是 `BACK_OFF` 0.5 m 让出靠墙侧吧凳（间隙约 9 cm）；吧凳位置是估计的（座高假设 0.75 m），实测后要按 `build_params.json` 的 `islands` 重算间隙；
  - 送杯任务 seed 0 布局 0、3 抓杯失败（10-28，新旧场景一样），疑似 10-27 的夹爪改动造成，要先修 `lift_cup` 的侧抓，再重跑送杯和倒水送杯；
  - 真机升降是速度接口，部署端要按官方 PD 示例把 `lift_joint_state` 换成 `HeightAdjust`；真机 `rt/hispeed_state` 高度的零点和仿真 0（最低）是否一致没核对；底盘加减速、腰和升降的动力学都没做辨识。

- **主工作区里未提交的改动**（10-20 晚核对）：`CLAUDE.md`、`HANDOFF.md`、`README.md`、`real2sim/scenes/SKILL.md`、`scripts/g1d/export_office_beans.py`，主要是「服务器切到 5090-2」那次的文档改动；主工作区的本地 `main` 还停在 `a694da5`，落后 `origin/main`。物体 SKILL 已随 PR #5 合并。
- **共享库缺 10-20 之后装的东西**：`/data/robodojo-assets/Assets` 是 10-20 的快照，之后装的内容没进来，缺 `Room/real_scene4` 和 `Eval_Layout/RoboDojo/` 下的 `g1d_school`、`g1d_mobile`（`real_scene5`、`g1d_shenzhen_lab` 已在 10-27 补装）。要用这几个场景，先在隔离目录跑 `build_asset.py` 验证，经同意后补装。worktree `.claude/worktrees/object-wizard` 里还有一份没提交的同类文档改动，已被这次提交取代，不要再合。
- **采集配置下的严格判据有方差**：同一组动作回放，2 条里有 1 条最后差 1 颗豆子。评估策略时，严格成功率要在同一布局上重复多次才有意义。
- **物体运行时随机还没有任务打开**：要用就在 `build_asset.py` 的 `RANDOMIZE` 加任务和标签，在隔离目录重新生成布局、跑脚本专家，先问用户（会改那个任务的评测布局）。打开前确认任务和脚本专家只从缩放后的包围盒取尺寸；`cup_grasp` 的 `contact_circle`、量杯腔体计数都没按缩放修正。
- **XPolicyLab 注册**：`XPolicyLab/utils/robot/_robot_info.json` 里还没有 `g1d*`，用 XPolicyLab 的 `train.sh` 会拿不到动作维度。要给 XPolicyLab 提 PR（子模块不在本仓库里改）。
- **legacy 数据集**：和新契约在头部图像键、指令两处不同；用它训练的策略，评估前要先对齐。
- **新流水线还没跑过整批**：collection_v3 是用旧采集器采的，下一批数据应该改用 `scripts/datagen/run_batch.py`。
- **学校场景**：桌面高度和底盘偏航都依赖假设（零升降、12 号电机即躯干偏航），要用卷尺和叠图核对；从 sys01 拷真机头部和腕部画面（`outputs/g1d-real2sim`）做叠图。杯盘要在数采平台登记实测后，按 `scripts/objects/SKILL.md` 重建。
- **共享库的倒豆布局过期**：`g1d`、`g1d_counter`、`g1d_lab` 的倒水、杯对杯布局是旧豆子参数（4 mm，`particle_mass` 6e-5），和当前 `build_asset.py`（5.6 mm）不一致；`g1d_shenzhen_lab` 已是新参数。要统一，就在隔离目录重跑 `build_asset.py`，经同意后替换（先备份）。
- **深圳实验室**：已合并、部署，10-27 装进共享库（整层房间版）；10-30 RTX 照片对色达标（L\* 63.6 / 66.3），照片叠图 3.7 px；站位卷尺（桌沿到根节点、横向偏移）和机器人相机三视角叠图后，`acceptance.py` 才能通过。
- **办公室房间位置**（11-06）：撤销 10-29 的 `ROOM_SHIFT`，房间回到照片位置；10-29 到 11-06 采的办公室数据背景是平移后的房间。
- **办公室灯光**（10-30）：按照片对色调暗、调暖后装进共享库；两批已发布的办公室倒豆数据是旧灯光下采集的，用它们训练的策略在 `g1d` / `g1d_beans_collect` 下评估时，画面会有偏移（头部 L\* 47.5 → 31.4）。要严格复现旧画面，用备份 `backup-shared-room12-relight-20261030-105847.tgz` 里的 `Room/real_scene1`。
- **吧台照片叠图不通过**（9.1 px，2 个视角）：现有照片修不了（见「最近任务」第一节），要补 3 张以上吧台正面照片或卷尺。办公室 10-30 下午已按照片拟合桌子（4.0 px），尺寸仍是 SfM 尺度，待卷尺核对；平台上办公室待管理员重新审核。
- **场景**：除深圳实验室外没有卷尺实测，都没有机器人相机叠图；`real_scene1` 和 09-21 那次真机运行时的摆放不一样，那批画面不能用来叠图。下次去现场按 `real2sim/scenes/SKILL.md` 一次采齐。
- **夹爪参数**：10-21 按下面的估算改成每指刚度 3.6e4 N/m、上限 55 N（之前 1e4、20 N）。**已有的两份 100 条量杯数据和 10-22 的深圳 500 条杯或马克杯数据（`g1d_shenzhen_pour_beans_cup_or_mug_500`）都是在旧参数下采的**，现在的 env 和它们不再完全一致；评估用这两份数据训练的策略时，要知道夹爪变了（夹持时的开度不变，力变大）。
  - **真机设定**（10-21 在 `ssh unitree` 上只读查看）：遥操作采集（`~/g1d_infra/teleop/robot_control/robot_arm.py`）、策略评测客户端（`~/client/jepa_g1d_client/g1d_jepa_client.py`、`motus_client`），以及 unitree_lerobot 官方的 `Dex1_1_Gripper_Controller`，用的都是电机层 PD：`kp=5.0`、`kd=0.05`、`tau=0`，读数 q 范围 0（闭合）到 5.36（张开）。每步指令都裁到当前位置附近：遥操作 ±0.18 rad（再加平滑滤波），评测客户端闭合时最多超前 0.3 rad（`GRIP_SQUEEZE`）。没有显式的力矩上限，真正决定夹持力的是 kp 乘以这个误差上限：遥操作最多约 0.9 N·m，评测最多约 1.5 N·m。
  - **换算成指尖力（估计，没实测）**：假设 q 和指尖行程成线性（每指 44.5 mm 对应 5.36 rad，约 8.3 mm/rad），一个电机同时推两指，那么每指的力约等于 60 × τ：遥操作约 55 N，评测约 90 N；每指的等效刚度约 3.6e4 N/m（仿真是 1e4）。没算传动效率和摩擦，实际会低一些。线性假设本身也没标定过（见下面的「真机对齐」）。
  - **要定准**：在真机上夹一个已知宽度的硬物，读电机 31、33 在 `rt/lowstate` 里的 `tau_est`，或者夹测力计直接量。
- **真机对齐**：
  - 动力学没做系统辨识；末端位姿动作还不支持（需要 G1-D 的 cuRobo 配置，并且左右臂各用一个 planner）；
  - 真机开环回放的关卡没有工具；
  - 真机夹爪读数 0–5.4 和指尖行程是否成线性没有标定；
  - 真机腕部相机的流名左右互换（部署端 `SWAP_WRISTS=True`）。
- **可达性**：杯对杯 seed 1、壶倒杯 seed 0 都是够不到的老问题。G1 手臂在桌面高度的可达距离约 0.45 m，自有任务的物体应放在 y≈[-0.55, -0.25]。
- **数采平台**：
  - 线上登记的场景（`registration.json` 和照片）和任务（`real2sim/tasks/*/registration.json`）要像物体登记那样拷回入库；
  - HTTP 明文传密码，API key 同样明文：给外部脚本长期用之前，网关要加 HTTPS（域名 + 证书）；数据集修改只存在平台数据库里（备份随状态目录），没有导出入库；
  - 拆分已上线：阿里云 `authorized_keys` 里 `5090-2` 隧道那行还留着 `permitlisten="0.0.0.0:10081"`（回滚用），稳定几天后删掉，只留 `127.0.0.1:18765`；`dsw-1` 的数据服务和隧道不随 DSW 实例重启自动恢复（重跑 `split.sh install-data`）；阿里云 2 核 1.8 GB，网关限 300 MB，留意 `state/gateway.log`；回滚到单机时，网关上新建的账号、改的密码、key 和 `dsw-1` 上的数据集修改不会自动带回；`_creator` 只有新记录有，旧记录靠 `owner` / `submitter` / `assignee` 或板块管理员的 key 改；
  - `5090-2` 上的资产库是手动刷新的元数据镜像；学校纸杯、纸盘的 `metadata.json`/`description.json` 是 10-20 从隔离目录 `school-scene-20261020-114517` 的 `ovl/Rigid/` 手动放进镜像的（共享库里没有），平台因此显示为「已入库」；下次整体重刷镜像会被删掉，要么先装共享库，要么重刷后再放一次；
  - 看不到 `scripts/datagen` 的产出（`quality.json`、数据集登记表）；
  - 场景的 `preview/scene.glb` 和 `preview/render/sim.jpg` 不入库，是手动同步到部署机的，场景重建后要重跑 `export_glb.py` / `render_scenes.py` 再同步；3D 预览要浏览器能访问 `registry.npmmirror.com`（three.js），访问不了时抽屉里显示加载失败，卡片和其他内容不受影响；
  - 公开仓库的 git 历史里仍然有运维细节，建议把仓库改为私有。
- **零碎**：
  - 旧批次 `office-beans-100-20261019` 的 final-audit 进程还在等一个不会完成的导出，需要手动结束；
  - 服务器的 `/usr/local/bin/ffmpeg` 不带 libx264，新建环境要在仿真环境的 `bin` 里链接系统的 `ffmpeg`；
  - 指定了 `robot_config`/`scene_config` 的 `_task.yml` 会覆盖 g1d 的机器人或场景。

## 下一会话

0. 模型管理（已上线）：问用户线上已有评测要不要整理成模型记录。
0. 平台拆分已上线（11-01 18:13）：改平台代码后，仿真后端照旧 `r2s deploy <sha>`，页面和账号相关改动还要 `split.sh gateway <sha>`（`index.html` 由网关提供），数据集相关 `split.sh data <sha>`；`split.sh status` 看三处。账号只在网关上管（成员管理页或 `gateway.py --add-user`，`5090-2` 的 `--add-user` 不再生效）。数据集盘点用 `ds_sync.sh`，它会就地更新 `dsw-1` 那份。要给外部长期用 key，先给网关上 HTTPS。
0. 场景验收（`chongzheng/scenes-complete-steps`）：四个完备场景的灯光、Isaac、共享库已在平台标完成；剩下的要去现场：卷尺（桌高、长宽、桌沿到根节点）、机器人头部 / 腕部画面加关节角（`overlay.py`，写进 `overlay`），以及灯光现场记录；吧台的照片叠图要补照片或卷尺后再拟合；办公室几何改过，请管理员在平台上重新审核。
0. 数据集管理（PR #52，已部署）：在成员管理里按人设两个板块的角色（原 2 个管理员现在是系统管理员）。
0. 物体指令名称（大类 + 3 级，`chongzheng/objects-name-levels`）：量杯 `00000/00001`、马克杯 6 件装库时跑 `apply`；新物体完备前在 `object_names.json` 补条目（`check` 会拦格式），重新生成过的物体要再 `apply`。同事的篮子、纸杯、塑料瓶生成脚本（不在 `main`）重跑会写回旧的 5 级名称或丢掉 `names`，重跑后要 `apply`。`z/objects-*` 分支合并时检查名称表是否对得上变体；实现 `g1d_pour_beans_any_cups` 时指令写成 `<source_cup>`、`<target_cup>`。
0. 物体 prompt v2（`chongzheng/platform-prompt-labels`）：合并后部署数采平台，管理员对东方树叶、农夫山泉等已确认的登记重新点确认；再按新 prompt 重做农夫山泉 00000 的照片标签（东方树叶等 `z/objects-plastic-bottle-00006` 合并后复核）。
0. RSI：先读 `rsi/AGENTS.md`。资产分池、ManiTwin 干扰物、Poly Haven HDR 已完成（见「最近任务」前两节），新资产在 `5090-2:/data/robodojo-runs/rsi-assets-20261024/`，用 `rsi_assets.py link` 合并进运行目录。下一步按优先级：材质（Poly Haven PBR 贴图转 MDL，官方材质被三套评测集用完了）→ 房间变体（新材质给 `Simple_Room` 换墙面）→ GSO 的鞋和玩具 → 任务物体的新实例 → 12 个 `_random` 任务基础版的 X5 脚本专家。每次加完新资产都要重跑 `rsi_assets.py scan` 并把 `pools.json` 入库。
0. 榜单：基线已停（16:35，用户要求），先问用户是否续跑；续跑后收两份基线（`smoke_results/baseline_*_20261022.md`，核对每个任务 `eval_time >= 1`），按任务对比 OpenWAM / pi0.5 / 有无官方数据；看失败视频做归类；然后开始把 `collect.py` 和插件接口推广到 dual X5，按优先级给无官方数据的任务写专家。
0. 实现平台登记的 `g1d_pour_beans_any_cups`：在平台任务抽屉复制「实现任务」文本交给 coding agent（输入 `real2sim/tasks/g1d_pour_beans_any_cups/registration.json`）。
0. 深圳实验室（已合并、部署、装共享库）：去现场量站位、拍头部 / 腕部画面做叠图（`overlay.py --env-cfg g1d_shenzhen_lab`）。
0. 部署机快进：别的会话在部署机上还有 28 个未提交文件，快进照 10-24 16:58 那次做（先 stash、快进、pop，新增 LFS 文件从本机补实际内容）。
1. 先看 `git log`、本文件和 `scripts/datagen/CONTRACT.md`。主工作区里还有物体建模 SKILL 会话没提交的改动（见"最近任务"里的"并行会话"）；拉取新的 `main` 前，先让那个会话提交，或者先 stash。
2. 下一批数据用新流水线采集。先跑单回合探针，确认 `joint_names`、夹爪 state 和图像都正常，再按 `scripts/datagen/SKILL.md` 批量采集、导出、审计、回放，最后登记。
3. 去现场按 `real2sim/scenes/SKILL.md` 采集（ChArUco 标定板照片、卷尺、灯光、机器人相机画面），在平台「登记场景」录入，回来跑 `overlay.py` 和 `acceptance.py`。
4. 给 XPolicyLab 提 PR，注册 `g1d*` 的动作维度；然后用一个 LeRobot 策略在 `--env-cfg g1d_beans_collect` 下走通"外部训练 → 本仓库评估"的整条链。
5. 学校场景：用户重建 sys01 连接后拷真机画面做叠图（`overlay.py --env-cfg g1d_school`）；要用学校场景做任务时，再写杯盘布局和任务。
6. G1-D 移动版：先修送杯任务布局 0、3 的抓杯（10-28 发现，见「最近任务」第一节）；在隔离目录跑完整 `build_asset.py` 和 `body_probe.py`（两个版本），征得同意再装共享库（连同 `lounge_chair`、带客区和岛台的 `real_scene2`、`g1d_counter_mobile` 布局）；送杯任务再跑 seed 1、2；要采身体自由度数据时，先改 CONTRACT 和录制器（`base_velocity`、`lift_joint_state` 还不进 16 维录制）。
