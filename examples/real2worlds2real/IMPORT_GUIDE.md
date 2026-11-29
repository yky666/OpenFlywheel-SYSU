# 专家与自有场景、动作接入

## 当前有哪些专家

| 范围 | 当前代码 | 含义 |
| --- | --- | --- |
| 本独立示例 | `g1d_nest.py` | 一套分阶段杯子套叠专家：接近、下降、真实夹持、抬起、姿态修正、搬运、插入、松爪、垂直抬离、退出。Dex1-1 已有验收记录；极光 Lite 的实际完成状态看 `aurora_task_result.json`。 |
| 本独立示例 | `--replay trace.json` | 回放保存的电机目标并重跑物理，逐步比较实际关节状态和最终任务验收；不是新的策略。 |
| 上游 Real2Worlds2Real | `real2sim/examples/station/cup_nest_factory.py`、`workspace_lift_factory.py` | 杯子套叠与杯子抬起的环境工厂，提供观测、动作、判据；不等于已经公开可直接运行的专家/预训练权重。任务专用策略后端未公开。 |
| 平台已有 Bench | `g1d_put_phone_into_the_box`、`g1d_bimanual_unscrew`、`g1d_pour_beans_cup_to_cup`、`g1d_folder_return_to_rack`、`g1d_fold_towel_twice` | 放手机、双臂拧盖、杯间倒豆、资料夹归架、抹布两折。源代码在平台主仓的 task/RoboDojo/tasks 与 scripts/datagen/plugins 等位置；没有在本次套叠示例中重新验收这些任务。 |
| 平台额外脚本 | `scripts/datagen/experts.json` | 还登记了颜色/形状分类、积木搭建、指定抓取、放托盘、排列、旋转、堆放及多个倒豆变体。本次只读取清单，不将“存在脚本”当作各场景已通过。 |

专家的可复用部分是任务阶段与相对物体的目标位姿。更换末端后，URDF、TCP、指垫、开合方向和碰撞外形都要重新绑定，再求解关节轨迹；不能把 Dex1-1 的关节数组直接交给极光 Lite。

## 已接入的五个登记场景

`--scene office|counter|shanghai|school|shenzhen` 会加载平台共享 Room USD、原有桌面/房间碰撞体和灯光；`--dual-view` 在同一个原生回合中同步录制全景与接触近景。场景绑定、桌高、机器人站位、登记升降与任务升降分别留档在 `scene_binding.json`。学校当前绑定卷尺实测 school_v2，新版任务验收尚未完成；旧四面绿幕视频不能作为新版通过证据。工作站配置已复制到本例 `scene_inputs/`，运行不依赖另一个 Bench checkout。

`run_registered_suite.py --output-dir <全新目录> --platform-root <平台目录> --asset <杯子USDZ>` 会冻结本例源文件并对两种夹爪、五个场景排队运行，输出原速完整视频、逐项验收和 `index.html`。仅在指定GPU有足够显存时启动，现有任务不会被终止。

## 导入自有场景

可以实现。当前 `--asset` 已经按 USD 引用方式加载完整杯子源场景，保留原网格、SDF、质量和材质。本示例有意约定 `/World/Objects/blue_cup` 与 `white_cup` 的对象路径，并自行设置初始布局；它不是任意场景的一键导入器。

换成自己的桌面、房间或物体时需要：

1. 提供 USD/USDZ 或转换后的网格资产，确认米制、Z 向上、世界/桌面/机器人基座坐标关系。
2. 为动态物体保留独立刚体、碰撞体与合理质量；背景网格不自动等价于可接触桌面。
3. 指定机器人资产 ID、基座位姿、左右 TCP、物体路径、桌面高度及初始物体位姿。
4. 将专家目标写为相对目标物体的抓取/放置位姿，重新做可达性、启动避碰与完整接触验收。
5. 使用与原任务相同的成功判据；换了几何尺寸后，插入深度等判据需要与任务定义明确对应。

如果接入上游 station，工厂遵循 `build(source, task, num_envs, run_dir)` 并返回带有 `reset/observe/step/measure/info` 的环境对象。原始场景只读，试验输出放独立 run_dir。上游工厂协议见：
https://github.com/real2worlds2real/real2worlds2real/blob/16f23f194c400220c5907fc5b446606676bd5fbf/real2sim/examples/station/README.md

## 导入自有动作

- **同本体原生轨迹**：现成 `--replay <run>/trace.json` 已可使用。每帧保存 `phase`、`target`（电机目标）和 `q`（参考实际状态），对应顺序在新运行的 `asset_binding.json/joint_names`，控制频率30Hz。回放也必须真实完成抓取与任务。
- **平台16维示教**：`L7 + 左夹爪1 + R7 + 右夹爪1` 要按关节名称映射到完整本体；升降和腰部必须给出。极光 Lite 归一化开合为0闭合、1打开，单爪位移为 `0.085 * action / 2` 米；Dex1-1 不能套用这个公式。
- **末端位姿轨迹**：需要位姿所属坐标系、旋转约定、左右 TCP、开合命令与时间戳；按新 URDF 做 IK 和限速后执行原生物理。
- **真人视频**：不能直接当作电机动作；先完成相机标定、物体尺度和位姿恢复、动作重定向，再补机器人抓取与碰撞验证。

当前 CLI 尚不直接读取通用 CSV、LeRobot HDF5 或任意平台16维数组；这些需要一个输入格式适配器。已有专家的路径和任务先验可以复用，但导入结果仍以完整物理回放为准。

## 极光 Lite 接触记录

`contact_samples.json` 保存原生接触对、最小间隙和冲量。`tactile_contacts.jsonl` 逐帧保存四个凝胶通道的冲量、原生平均接触力及仿真时间。它们是刚性凝胶碰撞的仿真接触数据，不是已标定的光学触觉图像。资产的真实 TCP、材料和触觉标定状态仍以平台 model_contract/fusion_contract 为准。
