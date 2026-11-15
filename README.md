> **学校独立维护仓库（2026-11-15）**：本仓库由团队持有的 Git 备份恢复，不属于 GitHub fork 网络。保留原代码历史、许可证和署名。默认 `main` 是仿真主仓，`school-web` 分支是学校版独立 Web 源码；`BanzhiFlywheelWeb` 子模块指向本仓的该分支。现有服务器运行状态、数据集及共享 Assets 不随 Git 推送自动发布。

<h1 align="center">BanzhiFlywheel</h1>

<h3 align="center">基于多智能体的 Real2Sim2Real 闭环自进化平台</h3>

<p align="center">
Unitree G1-D · Isaac Sim 5.1 / IsaacLab 2.3 · 基于 <a href="https://github.com/RoboDojo-Benchmark/RoboDojo">RoboDojo</a> 与 <a href="https://github.com/XPolicyLab/XPolicyLab">XPolicyLab</a>
</p>

## 项目简介

本项目以 RoboDojo 仿真与评测框架为基础，面向 Unitree G1-D 机器人构建「真实 → 仿真 → 真实」的闭环：由视频和多视角照片重建真实工位与物体的数字孪生，在 Isaac Lab 中批量生成示教数据，对外部训练得到的策略进行分级泛化评测，并将评测反馈用于下一轮数据生成，使数据与策略持续迭代。

项目的核心验证目标是：**仅使用仿真生成的轨迹训练策略，能够在真机上零样本（zero-shot）完成任务。**

本仓库是 RoboDojo 的派生仓库。上游的基准任务、评测客户端与 `scripts/robodojo.sh` 命令行均保持可用；本仓库在此之上增加了以下内容：

- G1-D 机器人本体及其夹爪、灵巧手、触觉传感器等候选末端；
- 真实工位与实物的数字孪生资产，以及配套的生成、检验与登记流程；
- G1-D 专用任务、脚本专家与仿真数据生成流水线；
- Real2Sim 数据飞轮平台（资产登记、数据采集、质检、模型评测、公开数据集管理）；
- 面向 RoboDojo 榜单的生成对抗式自我提升（RSI）协议与工具。

策略训练不在本仓库内进行。本仓库与训练侧之间的数据契约见 [`scripts/datagen/CONTRACT.md`](scripts/datagen/CONTRACT.md)。

## 目录

- [整体流程](#整体流程)
- [当前进展](#当前进展)
- [环境要求与安装](#环境要求与安装)
- [使用指南](#使用指南)
- [Real2Sim 数据飞轮平台](#real2sim-数据飞轮平台)
- [仓库结构](#仓库结构)
- [协作开发规范](#协作开发规范)
- [研究规划](#研究规划)
- [已知问题与限制](#已知问题与限制)
- [文档索引](#文档索引)
- [致谢与引用](#致谢与引用)
- [许可证](#许可证)

## 整体流程

```text
真实工位与实物 ──登记（照片、卷尺实测、称重）──▶ 数据飞轮平台
        ▲                                         │
        │                                         ▼
   真机部署与对照                    场景孪生 / 物体孪生（coding agent 建模、物理检验、入库）
        ▲                                         │
        │                                         ▼
  分级泛化评测 ◀── 外部训练 ◀── 仿真数据生成（脚本专家、严格验收、LeRobot 导出）
```

项目由以下几个相对独立的环节组成。每个环节都有对应的流程文档（`SKILL.md`），开展相关工作前应先阅读：

| 环节 | 主要代码 | 流程文档 |
| :-- | :-- | :-- |
| 物体孪生 | `scripts/objects/`（生成脚本、`check_object.py`） | [`scripts/objects/SKILL.md`](scripts/objects/SKILL.md) |
| 场景孪生 | `real2sim/scenes/<场景>/`、`scripts/scenes/`（ChArUco 标定、叠图、验收） | [`real2sim/scenes/SKILL.md`](real2sim/scenes/SKILL.md) |
| 数据生成与发布 | `scripts/datagen/`（采集、批量运行、导出、审计、回放、上传、任务插件） | [`scripts/datagen/SKILL.md`](scripts/datagen/SKILL.md) |
| 外部模型的仿真评测 | `bash scripts/robodojo.sh eval --env-cfg <数据集对应的 env 配置> ...` | [`scripts/datagen/SKILL.md`](scripts/datagen/SKILL.md) |
| 生成对抗式自我提升（RSI） | `rsi/`、`scripts/datagen/x5_layouts.py` | [`rsi/AGENTS.md`](rsi/AGENTS.md) |
| 数据飞轮平台 | `src/real2sim_platform/`（仿真后端）、子模块 `BanzhiFlywheelWeb/`（页面、网关、账号、数据后端） | [`AGENTS.md`](AGENTS.md)、`BanzhiFlywheelWeb/SPLIT.md` |
| 公开数据集盘点 | `scripts/datasets/`（扫描、汇总、巡检） | [`scripts/datasets/PATROL.md`](scripts/datasets/PATROL.md) |

## 当前进展

各项的详细状态、决策与验证记录以 [`HANDOFF.md`](HANDOFF.md) 为准，本节只给出概要。

### 机器人本体

默认本体为 G1-D 搭配 Dex1-1 两指夹爪（带腕部相机版）：

- 两条 7 自由度手臂（coupled 模式），关节角控制，动作频率 30 Hz（物理步长 `dt = 1/300 s`，每个动作 10 个物理步）。
- 头部双目相机取左眼 `cam_head`（棋盘格标定 fx≈279.5），两个腕部相机 fx≈314；外参采用宇树合同值，与真机画面的投影误差为 0.4–3.6 px。全身配色按产品图与真机画面核对。
- 夹爪按真机 kp 估算为每指刚度 3.6e4 N/m、夹持力上限 55 N，开合速度按真机遥操作数据限制为每指 0.064 m/s。仿真中可读取指垫夹持力 `obs["gripper_force"]`（单位 N，不写入数据集）。
- 接口与 unitree_sdk2 的 G1-D 示例保持一致，分为两个版本，分别对应官方标准版与旗舰版：

| 版本 | 机器人 | env 配置 | 附加动作键 |
| :-- | :-- | :-- | :-- |
| 桌面版 | `g1d` | `g1d`、`g1d_counter`、`g1d_lab`、`g1d_school`、`g1d_shenzhen_lab`、`g1d_beans_collect` 等 | 可选 `waist_joint_state`（[偏航, 俯仰] rad，对应官方 12、14 号电机）、`lift_joint_state`（[升降柱高度] m，0–0.42，按 76.5 mm/s 限速） |
| 移动版 | `g1d_mobile` | `g1d_mobile`、`g1d_counter_mobile` | 在桌面版基础上增加 `base_velocity`（[vx m/s, vyaw rad/s]，限幅 ±1.5、±0.6，与 `AgvClient.Move` 一致） |

附加动作键缺省时保持当前状态（底盘缺省时停车），因此既有的 16 维手臂加夹爪策略与数据不受影响。官方 URDF 仅含两个驱动轮，移动底盘以三个虚拟平面关节（x、y、偏航）驱动，轮子不转动、不参与碰撞。env 配置中设置 `observation.robot.body_states: true` 时，观测中增加腰部、升降柱状态，移动版另加实测 `base_velocity` 与相对回合起点的 `base_pose`。GPU 自检脚本为 `scripts/g1d/body_probe.py`。

此外接入了若干候选末端，均为完整的 G1-D 本体，仅用于仿真研究，尚未完成真机标定：

| 本体 | 末端 | 说明 |
| :-- | :-- | :-- |
| `g1d_aurora_lite_ws` | 双侧极光 Lite 夹爪，内置 G1-WS 触觉 | 由官方 STEP 生成 URDF，开度 0–85 mm；腕部转接、惯量、摩擦与触觉标定待确认。见 [`scripts/g1d/xense_gripper/README.md`](scripts/g1d/xense_gripper/README.md) |
| `g1d_sharpa_wave` | Sharpa Wave 灵巧手（每手 22 自由度） | 含 TacMap 触觉深度图。见 [`scripts/dexhands/README.md`](scripts/dexhands/README.md) |
| `g1d_wuji_hand2_1`、`g1d_wuji_hand2_2` | Wuji Hand2 2.1 / 2.2（每手 20 自由度） | 指尖原生接触力 |
| `g1d_inspire_rh56dftp` | 因时 RH56DFTP（每手 6 主动 + 6 从动关节） | 见 [`scripts/inspire/README.md`](scripts/inspire/README.md) |

四套灵巧手的综合核验（2026-11-03）见 [`scripts/dexhands/FOUR_HAND_VALIDATION.md`](scripts/dexhands/FOUR_HAND_VALIDATION.md)：136 个手部关节轴、240 个方向测试与 126 个接触组合通过；自由物体的抓起、保持与释放为 22/24（Wuji 2.1 双手保持球体失败）。该结果不等同于真机标定或全姿态保证。

### 场景孪生

`real2sim/scenes/` 下共有 5 个场景，每个场景对应一个 env 配置，评测和脚本演示时通过 `--env-cfg`（`scripted_demo.py` 中为 `--env_cfg_type`）选择：

| env 配置 | 场景 | 桌面高度 | 机器人站位 |
| :-- | :-- | :-- | :-- |
| `g1d` | `real_scene1` 办公室升降桌 | 0.68 m | 根节点 y=-0.73，升降柱 0 |
| `g1d_counter` | `real_scene2` 吧台（落地柜） | 0.833 m | 根节点 y=-0.80（底盘无法伸入柜下），升降柱各 0.0765 |
| `g1d_lab` | `real_scene3` 上海实验室培训桌 | 0.749 m | 根节点 y=-0.73，升降柱各 0.0345 |
| `g1d_school` | `real_scene4` 学校实验室绿幕桌 | 0.763 m | 根节点 y=-0.79、左偏 1.63°，升降柱 0 |
| `g1d_shenzhen_lab` | `real_scene5` 深圳实验室办公桌（卷尺实测） | 0.75 m | 根节点 y=-0.73（站位未实测），升降柱各 0.035 |
| `g1d_mobile` | `real_scene1` 办公室（移动版） | 0.68 m | 起点同 `g1d`，底盘可移动 |
| `g1d_counter_mobile` | `real_scene2` 吧台加左侧客区（移动版） | 0.833 m（客区圆桌 0.75 m） | 根节点 y=-0.853，底盘可移动 |

机器人站位与升降柱高度写在 `env_cfg/robot/<配置>.yml` 中。物体随机器人平移，同一编号的布局在各场景中物体相对机器人的位置保持一致（杯对杯倒豆的两个杯子按布局随机抽取，属于例外）。布局位于 `Assets/Eval_Layout/RoboDojo/<配置>/`，评测结果也按配置分目录存放。

几何来源与验收状态：前三个场景由照片拟合，尺度依赖先验；学校场景来自同事基于真机相机画面拟合的 MuJoCo 孪生；深圳实验室是首个通过平台登记、以卷尺定尺度的场景。手机照片叠图（`scene_spec.json` 的 `photo_overlay`）结果为：上海实验室 2.8 px、深圳实验室 3.7 px、办公室 4.0 px 通过，吧台 9.1 px 未通过。按机器人相机口径的验收（`python scripts/scenes/acceptance.py`）目前均为待完成。

### 物体资产

- **实物孪生**（`Assets/Object/Real2Sim/`）：按平台登记的实测尺寸、质量与照片，由 coding agent 编写参数化生成脚本建模，包括量杯、塑料马克杯、冷水壶、水杯、金属杯、陶瓷杯、纸杯、易拉罐、农夫山泉瓶（含可拧盖版本）、收纳篮、收纳盒、耳机充电盒、iPhone、裁纸刀、扶手椅、超细纤维毛巾等，多数带有尺寸、颜色、材质的泛化变体。每件资产的真实对应物与匹配程度登记在 [`real2sim/ASSETS.md`](real2sim/ASSETS.md)。
- **积木库**（`Assets/Object/Blocks/`，非孪生）：11 种形状 × 8 种颜色共 88 件实木积木，另有图案卡、分拣卡、窄木托盘与标记。
- **FMB 库**（`Assets/Object/FMB/`，非孪生）：由 [FMB](https://functional-manipulation-benchmark.github.io/)（CC-BY-4.0）的 CAD 转换：54 根插块（9 种截面 × 3 种尺寸 × 2 种长度）各 8 色共 432 件、3 块插孔板、2 个翻转工装、3 套互锁装配（底板 + 4 个零件），见 `scripts/objects/fmb.py`。
- **公开物体导入**：AgiBot GenieSim（`scripts/objects/geniesim.py`）、NVIDIA SimReady、ManiTwin、GSO，以及 Sand3D 刚体候选（`scripts/objects/sand3d.py`，平台「Sand3D」分组）。主要用于 RSI 的训练池与考场池。
- **颗粒与流体**：红豆采用 PBD 颗粒（直径 5.6 mm，与实测等体积），另有独立的刚体豆变体；开口冷水壶倒水保留率验证为 99.4%，封口对照为 99.98%。
- **柔性资产**（研究阶段）：布片、软块、湿巾袋等原型位于 `real2sim/prototypes/`，尚未通过基础资产验收，见 [`real2sim/prototypes/README.md`](real2sim/prototypes/README.md)。
- **指令名称**：每个物体及其变体都有一个大类名称和中英文各 3 个由简到详的名称，统一维护于 `scripts/objects/object_names.json`，已覆盖共享库中全部物体。任务指令模板中的 `<标签>` 从这些名称中取词。

### 任务与脚本专家

`task/RoboDojo/` 下共有 20 个 G1-D 任务：

| 类别 | 任务 |
| :-- | :-- |
| 倾倒 | `g1d_pour_water_into_cup`（壶倒杯）、`g1d_pour_beans_cup_to_cup`（两杯空中对倒）、`g1d_pour_beans_measuring_cups`（两只量杯对倒）、`g1d_pour_beans_plus`（从可盛豆的全部杯型中任取两只对倒并放回）、`g1d_pour_beans_cup_or_mug`（按指令选择量杯或马克杯）、`g1d_pour_beans_half_cup` / `g1d_pour_beans_half_cup_rigid`（倒半杯，颗粒豆 / 刚体豆） |
| 拾取与积木 | `g1d_general_pickup`、`g1d_stack_blocks`、`g1d_build_block_pattern`（照图案卡搭积木）、`g1d_sort_blocks_by_color` / `g1d_sort_blocks_by_shape`（按卡片分拣积木） |
| 积木原子任务 | `g1d_pick_named_block`、`g1d_place_block_on_mark`、`g1d_put_block_in_tray`、`g1d_stack_block_on_block`、`g1d_rotate_block_parallel`、`g1d_line_up_blocks` |
| 移动操作 | `g1d_deliver_cup_to_lounge`（从吧台取杯送至客区圆桌）、`g1d_pour_water_deliver_to_lounge`（倒水后送杯） |

`scripts/g1d/scripted_demo.py` 是基于仿真物体真值位姿与雅可比逆运动学的脚本专家，无需策略服务器即可完成抓取、搬运与倾倒。平台登记的任务定义、指令与采集轮次位于 `real2sim/tasks/` 与 `real2sim/collections/`。各任务的专家成功率见 `HANDOFF.md`。

### 数据与评测

- **数据集**：全部数据集登记在 [`scripts/datagen/registry.json`](scripts/datagen/registry.json)（当前 52 份），包括 G1-D 的倒豆、积木任务数据（多为每份约 100 条，增强倒豆为 1000 条）以及 RSI 使用的 RoboDojo 官方任务数据，格式为 LeRobot v3.0，部分已上传 ModelScope 私有仓库。
- **模型评测**：在平台上登记模型及其版本、测试基准（任务 × env 配置 × 布局 × 泛化档位）后提交评测，结果以 `result.json` 发布到平台。历次评测记录见 `real2sim/evals/`，涵盖 OpenWAM、pi0.5、EWAM、WanVlmMask 等模型及脚本专家基线。
- **RSI**：以 OpenWAM 在 RoboDojo 上微调后的开源权重为基模，在上游 54 个 dual X5 任务上进行多轮「生成数据 → 训练 → 对抗评测」迭代。官方评测资产严格保留、不用于训练，协议见 [`rsi/AGENTS.md`](rsi/AGENTS.md)。

## 环境要求与安装

**运行环境**：Linux 与 NVIDIA GPU（Isaac Sim 5.1），需预先安装 `git-lfs`。macOS 与云端 CPU 环境仅支持 CPU 检查与平台本地开发，不运行 GPU 仿真。

**仿真后端**：默认 `isaacsim`（Isaac Sim 5.1 + IsaacLab 2.3，PhysX）。另有 `mujoco`（MuJoCo 4.0，CPU 即可运行 G1-D 刚体任务，`pip install -r scripts/requirements-mujoco.txt`）和 `isaaclab_newton`（Isaac Sim 6.2 + IsaacLab 3.0，Newton 物理）；用 `--sim-backend <名称>` 或 `ROBODOJO_SIM_BACKEND` 选择，说明和限制见 [`env/backends/README.md`](env/backends/README.md)。

资产分为两部分，安装顺序为**先拉取代码，再下载官方资产，最后在资产目录中生成自建内容**：

- `real2sim/`（随仓库，二进制走 Git LFS）：重建场景、场景包、机器人 URDF 等无法重新生成的自建资产。
- `Assets/`（不入库）：由 `scripts/init_assets.sh` 从 Hugging Face 下载的 RoboDojo 官方资产（约 41 GB），实际位于 `.cache/robodojo_assets_repo/Assets`。G1-D 机器人、评测布局和自建物体均由下列脚本生成到此目录。

```bash
# 1. 拉取代码（含 LFS 文件）
git lfs install
git clone https://github.com/Zheng-Chong/BanzhiFlywheel.git RoboDojo && cd RoboDojo
git lfs pull                                    # clone 前未安装 git-lfs 时补拉
git submodule update --init XPolicyLab          # 平台开发另需 BanzhiFlywheelWeb（私有）

# 2. 安装环境：conda 环境 RoboDojo（Python 3.11）、子模块、Isaac Sim、IsaacLab、cuRobo
bash scripts/install.sh -i
conda activate RoboDojo

# 3. 下载 RoboDojo 官方资产，并生成 cuRobo 配置（下载后必须运行一次）
bash scripts/init_assets.sh
python utils/update_embodiment_config_path.py

# 4. 生成自建物体
#    实物孪生写入 Assets/Object/Real2Sim/，积木写入 Assets/Object/Blocks/，FMB 写入 Assets/Object/FMB/，
#    官方物体位于 Assets/Object/RoboDojo/；加载器按 Real2Sim、Blocks、FMB、RoboDojo 的顺序查找（env/global_configs.py 的 object_dir）。
#    注意：不要对 Real2Sim 运行官方库的 Rigid/format.py，否则会重排编号。
python scripts/objects/make_pitcher.py                # 冷水壶 pitcher
python scripts/objects/make_water_cup.py              # 水杯 water_cup
python scripts/objects/make_water_cup.py --plastic    # 塑料杯 plastic_cup 00000
python scripts/objects/make_plastic_cup.py            # 塑料杯 plastic_cup 00001–00007
python scripts/objects/make_plastic_cups.py           # 量杯 measuring_cup、塑料马克杯 plastic_mug（含泛化变体）
python scripts/objects/make_paper_cup.py              # 黑色纸杯 Clutter/paper_cup 00000–00006
python scripts/objects/make_school_tableware.py       # 学校纸杯 paper_cup、纸盘 paper_plate
python scripts/objects/make_metal_cup.py              # 金属杯 metal_cup
python scripts/objects/make_ceramic_cup.py            # 陶瓷杯 ceramic_cup
python scripts/objects/make_soda_can.py               # 易拉罐 soda_can 00006–00012（00000–00005 为导入网格）
python scripts/objects/make_plastic_bottle.py         # 带盖塑料瓶 plastic_bottle（Clutter/ 刚体，Articulation/ 可拧盖；标签需中文字体）
python scripts/objects/make_basket_cream.py           # 奶白镂空收纳篮 basket
python scripts/objects/make_basket_blue.py            # 浅蓝镂空收纳篮 basket
python scripts/objects/make_plastic_box.py            # 塑料收纳盒 plastic_box 00000–00006
python scripts/objects/make_airpods.py                # 耳机充电盒 airpods
python scripts/objects/make_iphone_17_pro_max.py      # iPhone 17 Pro Max（三种配色）
python scripts/objects/make_paper_knife.py            # 裁纸刀及三个颜色变体
python scripts/objects/make_wooden_arch_block.py  # 木质拱形积木；先核验当前实测确认版本
python scripts/objects/make_wave_curve_cup.py     # 波浪纹杯本体与3种颜色/材质变体；按登记生成
python scripts/objects/make_nano_glue.py         # nano glue measured twin (research candidate)
python scripts/objects/make_test_object.py       # 测试用物体 test_object（平台登记到入库流程的 10 mm PP 立方体）
python scripts/objects/make_lounge_chair.py           # 吧台客区扶手椅 lounge_chair（蓝、白）
python scripts/objects/make_microfiber_towel.py       # 超细纤维毛巾 Garment/microfiber_towel（PhysX 粒子布料）
python scripts/objects/make_wood_blocks.py            # 积木 wood_block_*（11 种形状 × 8 色）
python scripts/objects/make_pattern_cards.py          # 搭积木任务的图案卡 block_pattern_card
python scripts/objects/make_sort_cards.py             # 分拣任务的分拣卡 block_sort_card
python scripts/objects/make_block_tray.py             # 分拣任务的窄木托盘 block_tray
python scripts/objects/fmb.py fetch .cache/fmb && python scripts/objects/fmb.py convert .cache/fmb   # FMB 插块、插孔板、工装、互锁装配（需 cadquery-ocp、trimesh、shapely、usd-core）
python scripts/objects/object_names.py apply Assets/Object/Real2Sim Assets/Object/Blocks Assets/Object/FMB   # 写入指令名称

# 5. 构建 G1-D 机器人（读 real2sim/robot/g1d_v4，写 Assets/Robots/g1d/）与红豆材质，
#    将场景安装到 Assets/Room/real_scene*/，并为每个场景生成 G1-D 任务的评测布局。
#    该步骤会从 GitHub 拉取 unitree_ros 的 G1 URDF；离线时用 --src 指向本地镜像。
python scripts/g1d/build_asset.py
```

第 4 步必须在第 5 步之前完成，因为 `build_asset.py` 生成布局时需要读取壶和杯子的 `metadata.json`。

可选：`bash scripts/RoboDojo/download_data.sh`、`bash scripts/RoboDojo/download_ckpt.sh` 下载 RoboDojo 官方数据与模型权重。上游的安装细节见 [RoboDojo 文档](https://robodojo-benchmark.com/doc/usage/install-and-download/)。

## 使用指南

### 脚本专家演示

无需策略服务器，视频与 `_result.json` 写入 `eval_result/`：

```bash
CUDA_VISIBLE_DEVICES=1 PYTHONPATH=.:XPolicyLab EVAL_NUM=1 python scripts/g1d/scripted_demo.py \
    --env_cfg_type g1d --task_name g1d_stack_blocks --seed 0
```

### 策略评测

```bash
bash scripts/robodojo.sh eval \
    --policy-dir XPolicyLab/policy/<POLICY_NAME> \
    --task g1d_stack_blocks \
    --ckpt <CKPT_NAME> \
    --policy-env <POLICY_ENV> \
    --env-cfg g1d --action-type joint --eval-num 1
```

上游提供的 `doctor`、`server`、`client`、`smoke`、`benchmark`、`summarize`、`tasks` 等子命令见 [`scripts/README.md`](scripts/README.md)。验收时，每个任务必须以退出码 0 结束**并且**写出 `eval_time >= 1` 的 `_result.json`，仅凭退出码不足以判定成功。

### 仿真数据生成

脚本专家逐回合录制为 XPolicyLab 标准轨迹（HDF5），经任务插件严格验收后，使用 XPolicyLab 官方转换器导出为 LeRobot v3.0：

```bash
python scripts/datagen/run_batch.py --task g1d_pour_beans_measuring_cups --env-cfg g1d_beans_collect \
    --candidates 9 --shards 100-107 --gpus 0-7 --target 100 --output output/datagen/<批次>   # 多卡采集
python scripts/datagen/export.py --run output/datagen/<批次> --episodes 100 --name <名称>    # 在 LeRobot 环境中导出
python scripts/datagen/audit.py --dataset output/datagen/<批次>/lerobot/<名称>             # 独立审计
PYTHONPATH=.:XPolicyLab python scripts/datagen/replay.py --raw output/datagen/<批次>/raw/seed100 \
    --report output/datagen/<批次>/replay.json [--env-cfg g1d]                              # 开环回放一致性
```

### 资产物理检验

```bash
PYTHONPATH=. python scripts/objects/check_object.py Assets/Object/Real2Sim/Rigid/pitcher/00000 --image pitcher_check.png
PYTHONPATH=. python scripts/objects/check_pitcher_fluid.py --device cpu --out output/pitcher/fluid   # 加 --red-beans 测试红豆
```

流体检查必须使用 `--device cpu`（CPU 状态管线，PBD 求解仍在 GPU 上运行）；在 GPU 状态管线下粒子坐标不会回读，结果无效。

物体渲染图按 id（`<类型>/<类别>/<编号>`）存放在 `real2sim/objects/<id>/preview/`（不入库），实物照片在同级 `reference/`（入库，走 LFS）：

```bash
PYTHONPATH=. python scripts/objects/check_object.py Assets/Object/Real2Sim/Rigid/measuring_cup/0000{0,1} --image-dir real2sim/objects
```

### 导入 GenieSim 公开物体

原始资产采用 CC BY-NC-SA 4.0 许可，不属于实测孪生。

```bash
GIT_LFS_SKIP_SMUDGE=1 git clone --depth 1 https://modelscope.cn/datasets/agibot_world/GenieSimAssets.git <source>
git -C <source> lfs pull --include='objects/**'
# CPU 转换需要 usd-core 和 numpy；仅解析 item.py 中的字面量，不执行资产仓库代码。
python scripts/objects/geniesim.py select --source <source> --manifest selection.json
python scripts/objects/geniesim.py convert --source <source> --manifest selection.json --out <output>
PYTHONPATH=. python scripts/objects/check_object.py <output>/Object/RoboDojo/Rigid/<category>/00000 \
    --image-dir <preview-root> --white-background
```

筛选条件为无关节、最长边 3–50 cm、最短边不小于 3 mm。转换时会进一步检查 USD 的实际尺寸、质量、依赖与碰撞体，失败原因写入 `conversion.json`。原始 USD 的质量与摩擦予以保留，并记录与 JSON 的差异；原始质量超过 0.5 kg 时须显式设置 `mass_cap`，不做静默截断。资产统一为米制、Z 轴向上、包围盒中心为原点，编号带 `geniesim_` 前缀。USDZ 包是引用原始模型的适配层，**原始 checkout 必须保留在转换时的位置**，迁移后须在新位置重新转换。通过转换不代表通过落地、抓取、容器或任务验收，只有实际完成的检查才能登记为通过。

### 导入 Sand3D 公开刚体

[sand3d](https://github.com/Sandflow-ai/sand3d) 的 [sand3d-simready](https://huggingface.co/datasets/Sandflow/sand3d-simready) 与 [sand3d-articraft](https://huggingface.co/datasets/Sandflow/sand3d-articraft) 是泛化候选，不是按卷尺和秤建的孪生。数据集文件为 CC-BY-4.0；每行另有上游 `source_license` 与 `attribution`，必须原样保留。生成这些文件的库代码为 Apache-2.0。

```bash
# parquet 只读清单列。不读取、不执行 program，也不下载整个数据集。
python scripts/objects/sand3d.py select --rows <data/*/*.parquet> --manifest selection.json --limit 20
python scripts/objects/sand3d.py convert --source <含 usda/ 的目录> --manifest selection.json --out <output>
PYTHONPATH=. python scripts/objects/check_object.py <output>/Object/RoboDojo/Rigid/sand3d_<family>/00000
python scripts/objects/object_names.py apply <output>/Object/RoboDojo   # 名称已在 object_names.json
```

`select` 保留无关节、`license_status` 为 ok、来源许可为 CC-BY-4.0 / CC0 / Apache-2.0，且 F-score 不低于该数据集门槛（SimReady 0.70，Articraft 0.90）的行。`convert` 要求 USDA 为 Z 轴向上、米制、无关节，最长边 3–50 cm、最短边不小于 3 mm。上游 USDA 不含质量、惯量、摩擦和碰撞体；转换写入视觉网格的凸包（多于 64 个顶点时收到 64 个，以符合 PhysX 颗粒碰撞上限）和按凸包体积 × 250 kg/m³ 估计的质量，并在 `metadata.json` 的 `source` 中写明这是估计。摩擦沿用加载器默认值。`runtime_ready` 保持 false。输出目录是 `Object/RoboDojo/Rigid/sand3d_<family>/`，不写入 `Object/Blocks/`。落地检查通过之前不要提交长期资产库。

## Real2Sim 数据飞轮平台

平台是团队登记资产、管理数据和提交评测的统一入口，页面名为 BanzhiFlywheel，分为两个板块：

- **仿真平台**：资产（物体、场景、资产入库审核）、数据（任务定义、采集轮次、数据集、数据质检）、评测（模型管理、测试基准、模型评测）。
- **数据平台**：具身数据清单（随公开数据集盘点自动更新）；看板、质检、查询等页面建设中。

### 部署架构

自 2026-11-01 起平台拆分为三部分运行（`BanzhiFlywheelWeb/SPLIT.md`）：

| 组件 | 位置 | 职责 | 部署方式 |
| :-- | :-- | :-- | :-- |
| 网关 `r2s-gateway` | 阿里云 | 页面、账号、API key；对后端请求签名 | `bash BanzhiFlywheelWeb/split.sh gateway <sha>` |
| 仿真后端 `r2s-platform` | `5090-2` | 资产、场景、任务、评测；只响应网关签名的请求 | `ssh 5090-2 r2s deploy <sha>` |
| 数据后端 | `dsw-1` | 数据集目录与盘点、长期资产库 | `bash BanzhiFlywheelWeb/split.sh data <sha>` |

`5090-2` 上的平台由 `r2s`（`src/real2sim_platform/ops.sh`）管理，与所有人的工作区隔离：代码是某次提交的只读副本 `/opt/r2s-platform/current`，平台只写自己的状态目录 `/data/r2s-platform/state/`，该目录每小时备份到 `dsw-1`。读取登记、发布渲染与结果、同步资产、部署与回滚的完整规则见 [`AGENTS.md`](AGENTS.md)「Data Platform on `5090-2`」。**不得手动修改 `/opt/r2s-platform` 或状态目录，也不得从 `/root/RoboDojo` 启动平台。**

### 账号与权限

每位成员使用自己的账号登录，录入与质检结论自动以账号显示名署名。仿真平台与数据平台的权限相互独立：

- **系统管理员**：管理账号，在两个板块均为管理员。
- **仿真平台**：管理员（审核物体和场景、删除记录、审核资产入库）、成员（录入、质检、提交评测）、访客（只读）。
- **数据平台**：管理员（编辑、新增、删除数据集条目）、查看者。

自助注册须经系统管理员审核后方可登录。脚本和 agent 通过账号自建的 API key 访问平台（`Authorization: Bearer r2s_…`）：只读 key 仅能读取；读写 key 还可以创建记录、修改本账号的记录；任何 key 均不能删除记录或管理账号。会话有效期 14 天，同一用户名连续输错 5 次锁定 5 分钟。

### 本地开发

平台只依赖 Python 标准库，本机无 Isaac Sim 也可运行。页面、网关与数据后端位于私有子模块 `BanzhiFlywheelWeb/`，须先执行 `git submodule update --init BanzhiFlywheelWeb`：

```bash
python3 src/real2sim_platform/server.py --add-user admin --name 管理员 --admin   # 仅首次：创建系统管理员（密码至少 8 位）
python3 src/real2sim_platform/server.py                                          # 访问 http://127.0.0.1:8765
python3 src/real2sim_platform/test_server.py                                     # 自检
```

本地状态存放在 `.cache/`（SQLite 默认为 `.cache/real2sim_platform.sqlite3`，可用 `--db` 修改），扫描结果与人工录入分开存储，重新扫描不会覆盖录入内容。本地实例走 HTTP 明文传输，不应直接暴露在公网。

## 仓库结构

以下仅列出与本项目相关的部分，上游 RoboDojo 的结构见 `CLAUDE.md`。

```text
env/robot_manager/robot_config/g1d.py   G1-D 加载（直接读取 URDF）、材质绑定、夹爪参数
env/robot_manager/robot_class/g1d.py    G1DLeft / G1DRight 手臂类
env_cfg/g1d*.yml                        G1-D 运行配置（每个场景、本体或采集设置一个）
env_cfg/robot/g1d*.yml                  各配置的机器人站位与升降柱高度
env_cfg/sim/g1d_sim_config.yml          仿真步长 1/300 s
env_cfg/camera/g1d_camera.yml           头部双目与双腕相机
task/RoboDojo/{config,tasks}/g1d_*      G1-D 任务
scripts/g1d/                            机器人构建、脚本专家、布局生成、本体自检
  xense_gripper/                        极光 Lite / G1-WS 触觉夹爪本体
  calib_toolkit/                        同事提供的相机与动作标定工具包 V2（原样入库，尚未接入）
scripts/dexhands/、scripts/inspire/     灵巧手本体构建与核验
scripts/objects/                        物体生成、物理检验、公开资产导入、指令名称
scripts/scenes/                         场景工具：ChArUco 标定板、相机叠图、场景验收汇总
scripts/datagen/                        仿真数据生成与发布、RSI 工具；CONTRACT.md、SKILL.md、registry.json
scripts/datasets/                       公开数据集扫描、盘点与巡检协议
scripts/dsw/                            DSW 环境与资产恢复
scripts/check.sh                        提交前的 CPU 检查（CI 同样运行）
src/real2sim_platform/                  数据飞轮平台的仿真后端（server.py）与运维脚本 ops.sh（r2s）
BanzhiFlywheelWeb/                      子模块（私有）：页面、网关、账号与 API key、数据后端、长期资产库
rsi/                                    RSI 协议、资产分层、出题配置与基线
real2sim/                               自建资产与登记（随仓库，二进制走 Git LFS）
  ASSETS.md                             自建资产登记表：真实对应物、匹配程度、共享库状态
  ARCHIVES.md                           归档包登记表：压缩包存放于 GitHub Release
  robot/、embodiments/、grippers/       G1-D URDF 与各候选本体、夹爪的来源与模型
  scenes/real_scene{1..5}_*/            五个孪生场景 → Assets/Room/real_scene{1..5}
  objects/<类型>/<类别>/<编号>/          物体登记、实物照片 reference/ 与仿真渲染 preview/（后者不入库）
  tasks/、collections/、evals/          平台登记的任务定义、采集轮次与评测记录
  prototypes/                           柔性物体、触觉夹爪等研究原型
Assets/                                 官方资产与生成的 G1-D 资产（不入库）
HANDOFF.md                              跨会话交接记录
```

## 协作开发规范

### 资产存放位置

同一份资产可能存在于多处，修改前须明确所改的是哪一份：

| 位置 | 内容 | 是否入库 | 修改权限 |
| :-- | :-- | :-- | :-- |
| `real2sim/` | 无法重新生成的自建资产与登记 | GitHub，二进制走 LFS | 所有人，随代码提交 |
| `scripts/objects/`、`scripts/g1d/build_asset.py` | 可重新生成资产的生成脚本 | GitHub | 所有人；只提交脚本，不提交生成结果 |
| 本机 `Assets/` | 官方资产与上述脚本的生成结果 | 否 | 本人；可随时删除重建 |
| 长期资产库（`dsw-1`） | 共享资产的正本 | 否 | 提交后须经仿真平台管理员审核 |
| 共享资产库 `5090-2:/data/robodojo-assets/Assets` | 长期资产库的镜像，供评测与平台使用 | 否 | 仅由 `r2s sync-assets` 写入 |
| 隔离运行目录 `5090-2:/data/robodojo-runs/<名称>-<时间>/` | 个人实验的代码副本与资产覆盖目录 | 否 | 本人 |
| Hugging Face `RoboDojo-Benchmark/RoboDojo` | RoboDojo 官方资产 | — | 只读 |
| `output/`、`eval_result/` | 预览图、视频、评测结果 | 否 | 本人 |

基本原则：

- **不要在 `Assets/` 中存放需要入库的文件。** `init_assets.sh` 发现 `Assets/` 不完整时会将整个目录移为 `Assets.partial.<时间戳>`。
- **以仓库为准。** 共享资产库或本机 `Assets/` 与仓库不一致时，以 `real2sim/` 和生成脚本为准，重新运行 `build_asset.py`。
- **共享资产库可能落后于代码。** 每件自建资产是否已入库及其匹配程度，记录在 [`real2sim/ASSETS.md`](real2sim/ASSETS.md)。

### 新增或修改资产

1. **可由脚本生成的资产**（参数化物体、布局）：只提交脚本，并在「环境要求与安装」第 4 步或第 5 步补充生成命令。按平台登记为实物建模时，遵循 [`scripts/objects/SKILL.md`](scripts/objects/SKILL.md)。
2. **无法生成的资产**（照片重建的场景、实测的 URDF 与网格）：放入 `real2sim/`。`.usd`、`.usdc`、`.stl`/`.STL`、`.png`、`.jpg`/`.jpeg` 自动走 LFS；其他二进制格式（如 `.usdz`、`.glb`、`.obj`、`.mp4`）须先加入 `.gitattributes`，否则会以普通文件进入 Git 历史。**压缩包不得提交到仓库**：上传至 GitHub Release 并在 [`real2sim/ARCHIVES.md`](real2sim/ARCHIVES.md) 登记，仓库需要的内容解压后入库。`scripts/check.sh` 会拒绝新增的压缩包和 10 MB 以上的非 LFS 文件。
3. **安装到 `Assets/`** 统一由 `build_asset.py` 完成，不要手动拷贝：新场景加入 `SCENES`（同时新增 `env_cfg/g1d_<场景>.yml` 与 `env_cfg/robot/g1d_<场景>.yml`），新任务的布局加入 `G1D_TASKS`。
4. **登记**：在 `real2sim/ASSETS.md` 中新增或更新对应条目（真实对应物、各属性的匹配等级及依据、共享库状态）。

### 更新共享资产库

共享资产库会影响所有人的评测结果，其正本是 `dsw-1` 上的长期资产库（见 `BanzhiFlywheelWeb/ASSET_STORE.md`）：

1. 在隔离运行目录中验证：建立 `Assets/` 覆盖目录，待修改部分使用自己的副本，其余软链接到共享资产库，在此生成资产并运行评测。
2. 使用本人账号的读写 API key 提交验证过的产物：`asset_client.py submit <Assets/...> --root <含 Assets/ 的隔离目录> --note "..."`。
3. 仿真平台管理员在「资产 · 资产入库」中审核，通过后发布为新版本；在 `5090-2` 上执行 `r2s sync-assets`（定时器每 10 分钟也会自动同步），平台随之更新。
4. 在 `HANDOFF.md` 中记录提交内容与对应版本。

直接修改共享资产库目录不会被平台识别，并会在资产库发布新版本时被还原。

### 协作规则

- **开始前**：从最新的 `origin/main` 创建独立的 `git worktree` 与短分支（命名为 `<姓名>/<范围>-<简述>`，如 `zixuan/task-hang-mugs`），并阅读 `HANDOFF.md` 了解当前状态、决策与遗留问题。每个人（每个 agent 会话）使用各自的 worktree，不在同一工作区并行修改；`main` 不承载任务改动。
- **暂存**：只提交自己修改的文件，`git add` 时逐一列出，不使用 `git add -A`。
- **完成后**：更新 `HANDOFF.md`（日期、所做工作、关键决策、实际运行的验证、遗留问题），与代码放在同一提交中；通过快进或 PR 合入 `main` 后删除分支。不得强制推送共享历史。
- **提交信息**：`[Scope] type: 简述`。Scope 取 `Task`、`Env`、`Config`、`scripts`、`utils`、`fix`、`refactor`；type 取 `feat`、`fix`、`update`、`refactor`、`docs`、`chore`。
- **远程仓库**：只推送到 `origin`（`Zheng-Chong/BanzhiFlywheel`）；`upstream` 是 RoboDojo 官方仓库，不要推送。使用 GitHub CLI 时须用 `--repo` 指定仓库。子模块 `XPolicyLab/`、`third_party/` 不在本仓库中修改；`BanzhiFlywheelWeb/` 在其自身仓库中通过 PR 修改，再更新此处的子模块指针。
- **提交前验证**：运行 `bash scripts/check.sh`（对改动的 Python 文件执行 ruff，并运行单元测试、`task_inventory.py --check` 与 `git diff --check`），GitHub Actions 对每次推送和 PR 运行相同检查。修改任务、环境或资产时，还须在 GPU 服务器的隔离运行目录中运行一次脚本演示或评测，确认退出码为 0 且 `_result.json` 中 `eval_time >= 1`。
- **git-lfs**：macOS 上请安装官方二进制（[git-lfs releases](https://github.com/git-lfs/git-lfs/releases)），不要使用 Homebrew 安装。

## 研究规划

### 本体标定

- [x] 相机内参：棋盘格标定（头部 fx≈279.5，腕部 fx≈314）；外参采用宇树合同值，已用真机画面投影核对。畸变（< 2%）与腕部主点偏移尚未建模。
- [x] 采样频率对齐：仿真动作频率改为 30 Hz，与真机相机 30 fps 一致（`collect_freq: 30`、`render_interval: 10`）。
- [ ] 关节执行器系统辨识：当前刚度、阻尼为经验取值；需对关节施加阶跃与正弦指令并记录响应，实测夹爪开合时间与夹持力。
- [ ] 真机与仿真的同轨迹对比工具。
- [ ] 夹爪（含相机）精确建模：宇树未能提供与实际一致的 URDF。对于无法获得 URDF、关节参数和精确标定信息的定制本体，需要确定迁移方案。

### 环境建模验收标准

**场景**：

- 桌高、桌沿相对机器人的位置以卷尺实测，误差 < 1 cm；
- 用标定好的头部相机将仿真渲染与真机照片叠图，桌沿和物体轮廓偏差 < 5 px，每个场景至少 3 个视角；
- 灯具类型、位置与大致亮度按现场记录建模。

**实物**：选取 15–20 件真实物体（壶、杯、瓶、碗及若干常见干扰物），每件须有卡尺测量的关键尺寸（±1 mm）、称重（±5 g）、多角度照片，以及斜面滑动法粗测的摩擦系数。规则物体由 agent 编写参数化脚本生成（参照 `make_pitcher.py`），不规则物体采用摄影测量或 3D 生成模型并人工修正碰撞体。验收要求尺寸误差 < 2 mm 或 2%，质量直接采用实测值。

**物理检验**：每件资产须通过 `check_object.py` 的标准检验：

| 检验项 | 判据 |
| :-- | :-- |
| 落地静置 | 1 s 内稳定，倾斜 < 1°，速度 < 5 mm/s |
| 碰撞体 | 与桌面及其他物体初始无穿插；容器口未被碰撞体封闭 |
| 抓取 | Dex1 脚本抓起后保持 3 s 不滑落 |
| 盛液（仅容器） | 静置时液体保留率 ≥ 99% |
| 光照渲染 | 3 种灯光预设下无穿透、黑面、折射错误，并经人工复核 |

### 资产泛化

以倒水任务为例，物体按角色分为三类：

| 类别 | 实例数 | 来源 | 泛化维度 |
| :-- | :-- | :-- | :-- |
| 源容器（壶、瓶） | ≥ 12 | ≥ 3 件实物孪生 + 参数化变体 | 尺寸 ±20%（须可抓取），颜色 ≥ 4 种，材质 ≥ 3 种 |
| 接收容器（杯） | ≥ 15 | ≥ 5 件实物孪生 + 参数化变体 + RoboDojo 现有资产 | 同上，另加口径与高度变化 |
| 干扰物 | ≥ 30 | RoboDojo `Clutter` 库 + 实物孪生 | 仅要求稳定放置 |

每个类别按 7:3 划分训练实例与保留实例，保留实例不参与训练，专用于泛化评测。

### 分级泛化评测集

泛化按五个维度组织，每个维度对应模型的一类能力，维度内部分为三档：L0 为孪生，L1 为轻度扰动，L2 为训练范围全开，**L3 一律为训练中未见过的分布**。训练布局只覆盖到 L2。

| 维度 | L1 轻度 | L2 训练范围全开 | L3 分布外 |
| :-- | :-- | :-- | :-- |
| 空间关系 | 物体在孪生位置附近 ±5 cm、朝向 ±15° | 物体在全可达范围、朝向 ±30°；底座左右 ±3 cm、离桌 ±3 cm、偏航 ±5°；升降柱 ±2 cm；桌高 ±3 cm | 底座与桌高超出训练范围；物体位于可达边缘 |
| 场景视觉 | 灯光亮度、色温小幅变化 | 灯光位置与数量变化；桌面、地面、墙面换用训练池纹理；2–4 个干扰物 | 保留场景与纹理；6–10 个干扰物（含保留干扰物） |
| 物体属性 | 颜色随机 | 训练池同类实例与纹理；尺寸等比缩放 ±15% | 保留实例；缩放超出训练范围 |
| 视角成像 | 图像亮度、对比度、饱和度 ±10% | 相机外参偏移（头部 ±1 cm / ±2°，腕部 ±0.5 cm / ±2°）；图像扰动 ±25% 并加噪声 | 外参超出训练范围；模糊、过曝或欠曝 |
| 语言对齐 | 训练指令的同义改写 | 简短或详细描述；放置同类干扰物，须依靠描述区分目标 | 未见过的说法与属性组合；干扰物与目标仅差一个属性 |

评测布局均预先生成为固定 JSON，以保证可复现：综合等级 G0–G3（所有维度同时处于 L0–L3，布局数拟定为 25 / 50 / 50 / 50），以及单维度诊断（每维度每档 10 个，共 150 个），每个任务合计约 325 个布局。每个布局先由脚本专家试跑，剔除专家无法完成的布局，目标是 G0–G2 剩余布局上专家成功率 ≥ 80%。

### 从仿真轨迹到真机零样本

1. **差距分析**：`scripted_demo.py` 已能生成轨迹，差距在于规模与多样性（目标 500 条）、运动合理性（缺少质量指标）与控制对齐（尚未验证轨迹能否在真机上原样执行）。
2. **控制对齐**：仿真在每个动作的 10 个物理步内先线性插值、后保持，而真机控制器为宇树关节 PD 加通信延迟。需对齐动作语义（30 Hz 目标关节角，已完成）、底层跟踪（按真机阶跃响应拟合 PD 并加入延迟）、限幅（关节速度与加速度、夹爪速度与夹持力）以及中间插值方式。**训练前的关卡**是将仿真轨迹在真机上开环回放：物体按同一布局摆放，原样发送关节轨迹，回放成功才说明控制已对齐。
3. **面向 agent 的运动合理性反馈**：coding agent 每次修改生成代码后，自动运行一批布局并返回可执行性（关节速度、加速度、加加速度是否超限，是否接近关节极限或奇异位形）、安全性（最小间距、接触力峰值、物体滑脱）、自然度（与真机遥操作轨迹的统计差距）与结果（成功率、失败类型）指标及视频，使优化目标是「真机可执行」而非仅仅是仿真成功率。
4. **可证伪的对照**：仅用仿真数据（500 条）零样本上真机，对比仿真数据加少量真机遥操作数据（如 50 条），两者差距足够小才能得出「仿真可替代真机」的结论。首个验证任务选用 `g1d_general_pickup` 或 `g1d_stack_blocks` 等刚体任务，以排除流体仿真带来的额外差距。

## 已知问题与限制

- 倾倒类任务的脚本专家仅在部分布局上成功：壶位于右侧时右手倒壶够不到杯口，或壶身撞到持杯手；杯对杯任务中目标杯偏远时右手无法到达。仿真存在随机性，同一配置的多次运行结果也可能不同。
- 5.6 mm 的豆粒会堵塞 13 mm 的壶嘴，壶倒杯任务以部分倾倒为成功判据。
- G1 手臂在桌面高度的可达范围约 0.45 m，RoboDojo 原有任务中部分物体无法到达；自有任务的物体应放置在 y≈[-0.55, -0.25]。
- 末端位姿（ee）动作尚不支持，需要 G1-D 的 cuRobo 配置，并让 coupled 模式下左右臂各使用一个规划器。
- 自建物体中写入的 `friction` 字段不生效，运行时只读取 `physics.static_friction` 与 `dynamic_friction`。
- 视角成像维度的图像扰动须在观测送入策略之前施加，评测客户端尚未提供该接口。
- 各候选末端本体（极光 Lite、灵巧手）与柔性资产仍处于研究阶段，尚未完成真机标定与任务级验收。

## 文档索引

| 文档 | 内容 |
| :-- | :-- |
| [`HANDOFF.md`](HANDOFF.md) | 当前状态、决策、验证记录与遗留问题（跨会话交接） |
| [`CLAUDE.md`](CLAUDE.md)、[`AGENTS.md`](AGENTS.md) | 仓库约定、上游评测流程、平台运维规则（agent 必读） |
| [`scripts/datagen/CONTRACT.md`](scripts/datagen/CONTRACT.md) | 与训练侧的数据契约：格式、状态与动作语义、物理配置、真机映射 |
| [`scripts/datagen/SKILL.md`](scripts/datagen/SKILL.md) | 数据生成、发布与外部模型评测流程 |
| [`scripts/objects/SKILL.md`](scripts/objects/SKILL.md) | 物体孪生建模流程与指令名称规范 |
| [`real2sim/scenes/SKILL.md`](real2sim/scenes/SKILL.md) | 场景孪生建模与验收流程 |
| [`real2sim/ASSETS.md`](real2sim/ASSETS.md)、[`real2sim/ARCHIVES.md`](real2sim/ARCHIVES.md) | 自建资产登记表、归档包登记表 |
| [`rsi/AGENTS.md`](rsi/AGENTS.md) | RSI 协议（参与 RSI 的 agent 须遵守） |
| [`scripts/datasets/PATROL.md`](scripts/datasets/PATROL.md) | 公开数据集巡检协议 |
| [`scripts/dexhands/FOUR_HAND_VALIDATION.md`](scripts/dexhands/FOUR_HAND_VALIDATION.md) | 四套灵巧手的综合核验 |
| [`real2sim/prototypes/README.md`](real2sim/prototypes/README.md)、[`real2sim/prototypes/deformable_assets/README.md`](real2sim/prototypes/deformable_assets/README.md) | 柔性物体与触觉夹爪研究原型 |
| [`docker/README.md`](docker/README.md)、[`scripts/README.md`](scripts/README.md) | 上游的容器评测与命令行说明 |

## 致谢与引用

本项目基于 [RoboDojo](https://github.com/RoboDojo-Benchmark/RoboDojo)（[论文](https://arxiv.org/abs/2607.04434) | [文档](https://robodojo-benchmark.com/doc/)）与 [XPolicyLab](https://github.com/XPolicyLab/XPolicyLab) 构建，并使用了 [Isaac Sim](https://developer.nvidia.com/isaac/sim)、[IsaacLab](https://github.com/isaac-sim/IsaacLab) 与 [cuRobo](https://github.com/NVlabs/curobo)。第三方资产与模型的许可见各自目录下的说明（如 `scripts/dexhands/THIRD_PARTY_NOTICES.txt`）。

```bibtex
@article{chen2026robodojo,
  title={{RoboDojo}: A Unified Sim-and-Real Benchmark for Comprehensive Evaluation of Generalist Robot Manipulation Policies},
  author={Chen, Tianxing and Chen, Yue and Li, Zixuan and Tang, Junyuan and Su, Kailun and Wan, Weijie and Chen, Baijun and Lu, Haoran and Yan, Haowen and Su, Honghao and others},
  journal={arXiv preprint arXiv:2607.04434},
  year={2026}
}

@article{community2026xpolicylab,
  title={{XPolicyLab}: A Unified Standard and Open Ecosystem for Robot Policy Evaluation and Deployment},
  author={Community, XPolicyLab and Chen, Tianxing and Chen, Yue and Nian, Tian and Cai, Zijian and Chen, Guangyu and Lin, Wenwei and Liang, Qiwei and Xiang, Peicheng and Su, Kailun and others},
  journal={arXiv preprint arXiv:2608.09892},
  year={2026}
}
```

## 许可证

本仓库代码沿用 RoboDojo 的 [MIT License](LICENSE)。导入的第三方资产（如 GenieSim 的 CC BY-NC-SA 4.0）遵循其原始许可。
