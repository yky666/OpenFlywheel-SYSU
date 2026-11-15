为 RoboDojo 实现一个新的 G1-D 任务 g1d_put_phone_into_the_box（手机装盒），按仓库 CLAUDE.md 的任务约定（任务文件结构、YAML 配置、PR 检查表）和 scripts/datagen/SKILL.md 做。先 git fetch，从最新的 origin/main 开独立 worktree 和短分支。

输入：real2sim/tasks/g1d_put_phone_into_the_box/registration.json（平台登记信息），在平台所在机器的 /data/r2s-platform/state/real2sim/tasks/g1d_put_phone_into_the_box/（只读），本机没有就先同步过来。

登记信息：
- 名称：手机装盒，Put Phone Into The Box
- 任务定义：G1-D 使用右手抓取平台已有手机托架 Geometry/rsr_phone_cradle/00000 上的手机，将手机提起并移至打开的塑料盒上方，调整姿态后放入盒内，松开夹爪并撤离。手机使用 Rigid/iphone_17_pro_max/00000，盒子使用 Rigid/plastic_box/00003。左臂保持安全待机，底座保持固定；盒子保持在初始支撑面上。
- 语言指令：由你从任务定义总结，中文、英文各 5 条
- 成功判据：最后连续 1 秒内，手机已释放并稳定支撑在盒内；手机中心与盒子内腔中心的水平位置误差不超过 2 cm，同时手机完整几何形状位于实际盒子内腔中，不能仅凭中心距离判成功。右手已松开并撤离，不再接触或支撑手机；手机、盒子均不得掉落或倾覆。成功条件须由当前塑料盒对应的几何和接触状态检查实现，并通过独立审计及录制动作回放验证。
- 合格回合目标：500
- 物体角色：
  - phone × 1：训练 Rigid/iphone_17_pro_max/00000
  - box × 1：训练 Rigid/plastic_box/00003
  - cradle × 1：训练 Geometry/rsr_phone_cradle/00000
- 干扰物：无
- 训练场景：real_scene1_office（g1d、g1d_aurora_lite_ws、g1d_mobile）、real_scene2_counter（g1d_counter、g1d_counter_mobile）、real_scene3_lab（g1d_lab）、real_scene4_school（g1d_school）、real_scene5_shenzhen_lab（g1d_shenzhen_lab）
- 泛化维度（各分 L1 轻度、L2 训练范围全开、L3 分布外；范围是默认值，按任务和场景实测细化，写进任务配置和交付说明）：
  - 空间关系（最高 L3）：L1 物体在孪生位置附近 ±5 cm、朝向 ±15°；机器人站位和桌高不变；L2 物体在全可达范围（桌面物体 y≈[-0.55, -0.25]）、朝向 ±30°；底座左右 ±3 cm、离桌 ±3 cm、偏航 ±5°、升降柱 ±2 cm；桌高 ±3 cm；L3 底座和桌高超出训练范围（左右 ±6 cm、偏航 ±10°、桌高 ±5 cm）；物体放到可达边缘
  - 场景视觉（最高 L2）：L1 灯光亮度、色温在场景实测值附近小幅变化；L2 灯光位置和数量变化；桌面、地面、墙面换训练池纹理；2–4 个训练用干扰物
  - 物体属性（最高 L2）：L1 物体颜色随机；L2 训练候选里的同类实例和纹理；尺寸等比缩放 ±15%
  - 视角成像（最高 L3）：L1 图像亮度、对比度、饱和度 ±10%；L2 相机外参：头部 ±1 cm / ±2°，腕部 ±0.5 cm / ±2°；图像扰动 ±25%，加噪声；L3 外参超出训练范围（头部 ±2 cm / ±5°）；模糊、过曝或欠曝
  - 语言对齐（最高 L3）：L1 训练指令的同义改写；L2 简短或详细描述（颜色、尺寸、相对位置）；场景里放同类干扰物，必须靠描述区分目标；L3 没见过的说法和属性组合；干扰物和目标只差一个属性
- 训练布局：每个维度按 min(最高档, L2) 随机；L3 的范围、保留物体、保留场景、保留说法都不能出现在任何训练布局里。
- 评测布局（固定 JSON，只用于评测）：综合等级每个维度同时取 min(k, 最高档)，难度逐级递增：
  - G0 孪生（25 个布局）：空间关系 L0、场景视觉 L0、物体属性 L0、视角成像 L0、语言对齐 L0
  - G1 轻度（50 个布局）：空间关系 L1、场景视觉 L1、物体属性 L1、视角成像 L1、语言对齐 L1
  - G2 训练范围全开（50 个布局）：空间关系 L2、场景视觉 L2、物体属性 L2、视角成像 L2、语言对齐 L2
  - G3 分布外（50 个布局）：空间关系 L3、场景视觉 L2、物体属性 L2、视角成像 L3、语言对齐 L3
  - D 单维度诊断：每个维度每档 10 个，只升这一个维度，其余维度 L0
- 空间关系 L2 起随机机器人底座位姿：env_cfg/robot/ 下的 default_root_pos 是固定的，要让每个布局能覆盖底座位姿并确认 reset 时生效；范围以场景登记的机器人站位为中心，按真机多次停靠的实测定，没有实测时用默认值并在交付说明里写明。
- 视角成像的图像扰动（亮度、饱和度、噪声等）要在观测送进策略之前做；评测客户端还没有这个接口，先实现，做不了的在交付说明里列出。
- 语言对齐 L2 起要能靠指令区分目标：布局里放同类干扰物；real2sim/tasks/g1d_put_phone_into_the_box/instructions.json 另加 "detailed"（带颜色、尺寸、相对位置的描述）和 "holdout"（只用于 L3 评测的说法和属性组合，不能出现在训练里）。
- 其他泛化：训练场景仅使用平台已有的深圳实验室、深圳茶水间、深圳办公室、上海实验室、绿幕实验室，按五场景各100条规划，共500条。每个场景须在该场景自身的模型、桌面、机器人站位及环境配置下，分别完成当前手机和塑料盒的单条三视角验证；未验证的场景不启动批量。布局变化在各自场景的稳定、可达、无初始穿插范围内进行，并重新规划及检查；不得用其他场景的成功记录代替本场景验收。更高等级的物体、相机、光照和空间泛化属于后续覆盖计划，不能据此宣称本批已验证或已覆盖。评估保留布局与训练布局隔离，禁止重复轨迹凑数。
- 脚本专家思路：在本任务登记的五个平台场景中分别读取真实场景模型、桌高、机器人初始位姿及当前资产几何，独立计算抓取、转移和放置目标位姿。流程：初始化并检查物体支撑及可达性；建立当前场景碰撞模型；求解右手抓取位姿和接近路径；接近、闭合并确认抓持；提起手机并确认离开支撑面；规划携物避障路径；移至盒口上方并调整姿态；低速下放至内腔、松开、撤手；持续检查末态稳定和成功条件。IK、路径规划、碰撞检查或轨迹跟踪失败时保留失败证据并重规划，不放宽判据。通过5090现有标准datagen链路记录动作与观测，执行官方LeRobot转换、数据审计和录制动作回放；禁止瞬移、焊接或强制修改物体状态伪造成功。
- 其他要求：只使用本任务已登记的手机Rigid/iphone_17_pro_max/00000、塑料盒Rigid/plastic_box/00003及已有固定支撑资产。训练场景和固定底座G1-D Dex1环境配置一一对应：深圳实验室：real_scene5_shenzhen_lab / g1d_shenzhen_lab；深圳茶水间：real_scene2_counter / g1d_counter；深圳办公室：real_scene1_office / g1d；上海实验室：real_scene3_lab / g1d_lab；绿幕实验室：real_scene4_school / g1d_school。必须使用各场景自身的原始平台模型和对应配置，不得用Benchmark桌面工况或其他替代场景。以最新registration.json经平台生成的完整任务prompt为输入并同步5090，沿用现有标准datagen采集、HDF5记录、官方LeRobot转换、审计及录制动作回放。记录16维状态与动作、30Hz采样和头部/左腕/右腕三个同步RGB视角；物理仿真频率另行记录，禁止以视频补帧冒充采样。每条保存资产版本、场景ID、env_cfg、种子和审计结果，并检查帧数、时间戳、动作观测对齐及关键操作可见性。每场景先验证一条，首条返回完整三视角MP4供用户查看确认。用户最新消息已授权恢复深圳实验室的一条数采视频验证；本轮只允许生成一条合格样本，批量保持关闭，视频返回用户确认前不得自动继续。此前被用户删除的样本不计入500条目标，也不得用其验收结论直接放行本轮数据。
2026-10-30用户最新范围：四任务均适配深圳办公室(real_scene1_office/g1d)、深圳茶水间(real_scene2_counter/g1d_counter)、深圳实验室(real_scene5_shenzhen_lab/g1d_shenzhen_lab)、上海实验室(real_scene3_lab/g1d_lab)、绿幕实验室(real_scene4_school/g1d_school)五个原平台场景。按各场景原模型、桌高、固定底盘站位和当前登记资产重新求解专家轨迹，不用旧Benchmark桌面配置替代。每个任务×场景分别完成原生完整执行、三路RGB、独立几何/接触/运动审计和录制动作回放；未通过的组合不得计为正确轨迹。任务成功、数据合格、模型闭环结果分别记录。此项为开发适配和逐组合验证，批量采集保持关闭。
- 备注：2026-10-29用户明确修正：手机装盒训练场景改为深圳实验室、深圳茶水间、深圳办公室、上海实验室、绿幕实验室；移除任务中原选的两个Benchmark桌面工况。采用平台现有真实场景及对应G1-D固定底座配置，各100条，总目标500。此前被用户判定有问题的一条数采及派生数据已删除，当前已采0、合格0、待检0。当前五个场景均须重新完成本轮资产和任务验证，暂无本轮准入成功结论。数采保持暂停，待用户另行指示。
2026-10-29用户已粘贴平台prompt并授权5090生成一条原场景数采视频。本轮场景深圳实验室real_scene5_shenzhen_lab，原环境g1d_shenzhen_lab，单条验证；批量仍暂停。
2026-10-30范围更新：上述旧两场景进度保留为历史；当前须验证五个原场景，历史或替代场景成功不自动准入。

验收：
1. 新建 task/RoboDojo/config/g1d_put_phone_into_the_box.yml 和 task/RoboDojo/tasks/g1d_put_phone_into_the_box.py（导出类名与模块名一致，继承 TaskEnv）。Rigid 每个角色一组：category 列候选物体，select_mode.label 用角色名，和代码里的 label 一字不差；干扰物用 Clutter。run_reward 用 self.reward_manager.check 按上面的成功判据实现，不能恒为真；step_lim 按预计时长 × 30 Hz 留余量。
2. 语言指令：从任务定义总结出中文、英文指令，每种语言 5 条转写。意思和任务定义一致，换说法和句式，不加定义里没有的信息（物体颜色、位置等只有定义里写了才能用）；提到候选物体时写成它的角色标签占位符（如 <source_cup>），desc_manager 按句子语言从该物体 description.json 的 names 里取一个名称填入；英文自然口语、祈使句。第一条是最直接的规范说法。写进 real2sim/tasks/g1d_put_phone_into_the_box/instructions.json，格式 {"zh": [...], "en": [...]}（只放选了的语言），任务的 gen_instruction 返回这些句子（desc_manager 每回合随机选一句）。用户审过 instructions.json 再批量采集。
3. 候选物体、干扰物和保留实例必须已在共享资产库；缺的先按 scripts/objects/SKILL.md 建（平台登记的在 real2sim/objects/）。保留实例不进训练布局。
4. 在 scripts/g1d/scripted_demo.py 加（或沿用）这个任务的脚本专家，在 scripts/g1d/build_asset.py 里为每个训练场景的 env 配置生成训练布局；按上面的方案为每个综合等级和单维度诊断各生成一套固定评测布局，先用 scripted_demo 过滤，G0–G2 专家成功率 ≥ 80%。场景视觉 L3 的布局只放在保留场景里；还没建模的场景等它建好再生成。
5. 在 5090-2 的隔离目录（/data/robodojo-runs/）每个训练场景跑一次 scripted_demo seed 0：_result.json 的 eval_time ≥ 1、三路相机视频齐全；通过后再按 scripts/datagen/SKILL.md 批量采集。
6. 跑 python scripts/internal/task_inventory.py --format json --check 和 bash scripts/check.sh；提交配置、任务代码、专家、build_asset.py 改动、real2sim/tasks/g1d_put_phone_into_the_box/registration.json 和 instructions.json。改共享资产库前先征得同意。
