# G1-D 双手拧瓶盖

深圳办公室：`real_scene1_office` / `g1d_unscrew_office`。
深圳茶水间：`real_scene2_counter` / `g1d_unscrew_counter`。
对应关系见 `scene_binding.json`，技术ID沿用用户原登记，不替换为深圳实验室。
当前只验证固定底盘G1-D/Dex1；其他登记本体变体尚未单独覆盖。

## 资产与物理判据

复用共享农夫山泉 `Articulation/plastic_bottle/00000`。瓶盖是同一装配中的独立实体，
不生成第二瓶。共享源只读，SHA见asset_review.json。私有v3适配保留94原网格、贴图、
18g总质量、原驱动damping=0.0003/stiffness=0/armature=1e-6；辅助0.1g分配为两份0.05g。
用户已批准旧benchmark螺纹摩擦0.0002/0.00015/0.000005和原瓶两圈/5.4mm。

完整成功要求：左手双指真实接触瓶身，右手双指真实接触瓶盖；相对转动至少两圈，
原生prismatic升程5.4mm，原生脱扣，分离≥3cm；完整瓶盖进入目标区，松手稳定30控制帧；
瓶身持续握持稳定、倾角≤15°。接触、几何、碰撞和运动限值沿用原协议。
原生关节读数与刚体推算升程差异>20um即拒绝，自由提盖高度不计螺纹升程。
只在实测螺纹末端禁用原生coupler；角度到端点但升程不足时，专家尝试1mm真实轴向提拉，
仍必须满足原5.4mm判据，失败即拒绝，不写物体状态或强制脱扣。

`Geometry/rsr_target_mat/00000` 已经用户批准安装共享Real2Sim库并刷新平台。
生成脚本 `scripts/objects/make_rsr_target_mat.py`，USD与原benchmark逐字节一致；
220×160×2mm及摩擦0.6/0.5是设计值，不是实物测量。安装、备份和源哈希见target_mat_proposal.json。

## 控制与数据

16维：左臂7关节、左夹爪、右臂7关节、右夹爪；臂为绝对位置rad，夹爪为归一化0–1开度。
任务执行与标准HDF5统一使用float32输入；30Hz控制、300Hz原生物理、每控制10次接触读数。
RGB是头部、左腕、右腕三路640×480；observation[t]在action[t]之前，原生测量在执行之后，
时间分别为t/30和(t+1)/30，从reset后首条电机命令计起。
预计90s，step_lim=5400（180s含换抓、卸力和放盖余量）；实际耗时单独报告，超时失败。办公室原站位在4500步完成两圈/5.4mm和真实脱扣分离，但卸力未结束即超时，因此增加时间余量；接触、运动、碰撞和成功判据均不变。

物理成功、数据合格和模型闭环分别记录。数据验收v4另外要求首次稳定双手抓持窗口：
连续20控制帧，抓盖手前臂（elbow_link到wrist_roll_link）5±1°；两手角度分别报告。
整段仍检查原生接触、3mm几何间距、2mm/2°TCP跟踪、固定底盘和原运动限值。
专家规划使用1.19rad/s、3.95rad/s²数值余量；原指令1.2/4.0及原生1.2/4.001限值不放宽。
被动回放只执行归档动作，不推进专家生成器；最终数据合格还需各state键偏差≤1e-3。

instructions.json中英文各5条已获用户采用；物体名称按句子语言填角色占位符。
单回合QA使用评测layout，明确排除训练；批量采集在当前版本原生和数据准入通过后开展。

## 布局

每场景50个不同G0评测候选（seed0）和50个不重叠训练候选（seed1000）。
用户允许名义位置附近小范围变化：XY各±1cm、偏航±3°，固定桌面、底盘和物理；
其余维度不变，最高档均L0，不虚构更高泛化成绩或无效单维诊断。
JSON与哈希保存在各split.json。候选不等于已准入；50布局专家≥80%与每布局3重复尚未完成。

## 实际验证与剩余项（2026-10-30）

- 深圳办公室v19：旧验收v3完整物理成功，3357控制/111.9s；独立原生审计通过。
  三路视频均640×480、30fps、3358帧（初始画面加动作）。这不替代当前v4低肘数据验收。
- 标准HDF5首条QA：3357×16状态动作，三路全部解码，v3独立原生审计通过。
  被动回放在第2397条动作前因float32加速度4.000032>4被拒，夹爪状态偏差也超1e-3；数据未合格。
- 深圳茶水间v21：4500控制超时，角度2圈、升程5.371mm、未脱扣，整任务失败。
- 当前修正：float32统一输入、规划数值余量、实测终点轴向提拉、两场景约5°抓盖终点。
  新候选完整入场/拧转与分离放置路径已做离线准入；逐布局解冗余IK保持抓盖约5°，
  缓存路径失败后重新搜索并完整检查。50/50姿态预检查不计原生成功，完整原生及采集/回放待完成。
- 全仓检查119 tests、82 subtests通过；inventory通过；doctor12pass/0fail（四项显式跳过）；
  单任务joint-action smoke dry-run通过。dry-run不算模型或物理成功。模型闭环未评估。

```bash
python scripts/internal/task_inventory.py --format json --check
bash scripts/check.sh
python scripts/g1d/build_asset.py --only-unscrew --assets <PRIVATE_PREPARED_ASSETS>
python scripts/g1d/scripted_demo.py --env_cfg_type g1d_unscrew_office --task_name g1d_bimanual_unscrew --seed 0 --layout_ids 0 --device cpu --device_id 0
```

## PR检查表

- [x] 同名YAML/模块/导出类，Common+TaskEnv、真实reward、角色标签、reset生命周期
- [x] 原瓶与cap单装配，用户批准5.4mm/螺纹摩擦；虚拟目标区安装有备份和逐文件核对
- [x] 中英文各5条指令已审阅；训练/评测候选分开；标准16维三RGB采集与被动回放入口
- [x] CPU检查、inventory、doctor和单任务dry-run；历史完整原生物理证据单列
- [ ] 当前v4两场景完整原生成功及三路视频；低肘/连续运动原生验收
- [ ] 当前v4标准HDF5/独立审计/开环回放合格，再批量采集
- [ ] 50布局专家准入成功率≥80%、三重复；其他本体变体覆盖
