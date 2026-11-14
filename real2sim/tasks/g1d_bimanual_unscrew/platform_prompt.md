为 RoboDojo 实现一个新的 G1-D 任务 g1d_bimanual_unscrew（双手拧瓶盖），按仓库 CLAUDE.md 的任务约定（任务文件结构、YAML 配置、PR 检查表）和 scripts/datagen/SKILL.md 做。先 git fetch，从最新的 origin/main 开独立 worktree 和短分支。

输入：real2sim/tasks/g1d_bimanual_unscrew/registration.json（平台登记信息），在平台所在机器的 /data/r2s-platform/state/real2sim/tasks/g1d_bimanual_unscrew/（只读），本机没有就先同步过来。

登记信息：
- 名称：双手拧瓶盖，Bimanual Unscrew and Place Cap
- 任务定义：左手握住瓶身，右手双指握住瓶盖，保持瓶身稳定，逆时针拧开，分离瓶盖并放到指定区域。瓶盖属于同一螺纹瓶装配，不能重复生成第二个瓶子作为瓶盖。
- 语言指令：由你从任务定义总结，中文、英文各 5 条
- 成功判据：沿用原benchmark完整判据：双手分别真实接触瓶身和瓶盖；相对转动至少2圈、沿螺纹上升至少5.4mm；脱扣并分离至少3cm；瓶盖进入目标区松手稳定，瓶身倾斜不超过15°。最新低肘/连续运动质量要求另行原生验证，历史成功不能替代。
- 用手：双手
- 预计时长：90 s
- 物体角色：
  - bottle × 1：训练 Articulation/plastic_bottle/00000
  - cap_zone × 1：训练 Geometry/rsr_target_mat/00000
- 干扰物：每回合 0–0 个
- 训练场景：real_scene1_office（g1d、g1d_aurora_lite_ws、g1d_mobile）、real_scene2_counter（g1d_counter、g1d_counter_mobile）、real_scene3_lab（g1d_lab）、real_scene4_school（g1d_school）、real_scene5_shenzhen_lab（g1d_shenzhen_lab）
- 泛化维度（各分 L1 轻度、L2 训练范围全开、L3 分布外；范围是默认值，按任务和场景实测细化，写进任务配置和交付说明）：
  - 空间关系：不变，所有布局与孪生一致
  - 场景视觉：不变，所有布局与孪生一致
  - 物体属性：不变，所有布局与孪生一致
  - 视角成像：不变，所有布局与孪生一致
  - 语言对齐：不变，所有布局与孪生一致
- 训练布局：每个维度按 min(最高档, L2) 随机；L3 的范围、保留物体、保留场景、保留说法都不能出现在任何训练布局里。
- 评测布局（固定 JSON，只用于评测）：综合等级每个维度同时取 min(k, 最高档)，难度逐级递增：
  - G0 孪生（50 个布局）：空间关系 L0、场景视觉 L0、物体属性 L0、视角成像 L0、语言对齐 L0
  - D 单维度诊断：每个维度每档 3 个，只升这一个维度，其余维度 L0
- 其他泛化：当前两场景L0；用户允许在名义布局附近XY各±1cm、偏航±3°生成50个不同G0候选，每布局重新规划、碰撞检查及独立验收。其余泛化维度不变，未声明L1-L3覆盖。正式每布局3次重复需在开发准入后执行。
- 脚本专家思路：复用农夫山泉原资产 Articulation/plastic_bottle/00000，保持原尺寸、贴图、质量及两圈/5.4mm螺距。左手稳瓶、右手低肘旋拧；原专家的抓姿、阶段和路径作为先验，按实际位姿重规划。螺纹末端才允许原生释放瓶盖，禁止传送、强制附着或提前释放。
- 其他要求：固定底盘；保留G1-D/Dex1名义模型与原任务物理。记录头部、左腕、右腕三路RGB和16维双臂/夹爪状态动作；时间戳及动作语义明确。成功、数据合格和模型闭环效果分别记录；不得放宽接触/碰撞限值或复制轨迹凑数。
2026-10-30用户最新范围：四任务均适配深圳办公室(real_scene1_office/g1d)、深圳茶水间(real_scene2_counter/g1d_counter)、深圳实验室(real_scene5_shenzhen_lab/g1d_shenzhen_lab)、上海实验室(real_scene3_lab/g1d_lab)、绿幕实验室(real_scene4_school/g1d_school)五个原平台场景。按各场景原模型、桌高、固定底盘站位和当前登记资产重新求解专家轨迹，不用旧Benchmark桌面配置替代。每个任务×场景分别完成原生完整执行、三路RGB、独立几何/接触/运动审计和录制动作回放；未通过的组合不得计为正确轨迹。任务成功、数据合格、模型闭环结果分别记录。此项为开发适配和逐组合验证，批量采集保持关闭。
- 备注：办公室有历史整任务成功，但最新低肘要求尚未通过；吧台整任务尚未成功。标准数采器未接入。不可将CPU路径或端点证书当作物理成功。
2026-10-29 用户确认沿用原瓶5.4mm并修正验收；允许小范围位置变化生成50个不同布局。旧8mm结果不计此版本通过。
2026-10-30范围更新：上述旧两场景进度保留为历史；当前须验证五个原场景，历史或替代场景成功不自动准入。

验收：
1. 新建 task/RoboDojo/config/g1d_bimanual_unscrew.yml 和 task/RoboDojo/tasks/g1d_bimanual_unscrew.py（导出类名与模块名一致，继承 TaskEnv）。Rigid 每个角色一组：category 列候选物体，select_mode.label 用角色名，和代码里的 label 一字不差；干扰物用 Clutter。run_reward 用 self.reward_manager.check 按上面的成功判据实现，不能恒为真；step_lim 按预计时长 × 30 Hz 留余量。
2. 语言指令：从任务定义总结出中文、英文指令，每种语言 5 条转写。意思和任务定义一致，换说法和句式，不加定义里没有的信息（物体颜色、位置等只有定义里写了才能用）；提到候选物体时写成它的角色标签占位符（如 <source_cup>），desc_manager 按句子语言从该物体 description.json 的 names 里取一个名称填入；英文自然口语、祈使句。第一条是最直接的规范说法。写进 real2sim/tasks/g1d_bimanual_unscrew/instructions.json，格式 {"zh": [...], "en": [...]}（只放选了的语言），任务的 gen_instruction 返回这些句子（desc_manager 每回合随机选一句）。用户审过 instructions.json 再批量采集。
3. 候选物体、干扰物和保留实例必须已在共享资产库；缺的先按 scripts/objects/SKILL.md 建（平台登记的在 real2sim/objects/）。保留实例不进训练布局。
4. 在 scripts/g1d/scripted_demo.py 加（或沿用）这个任务的脚本专家，在 scripts/g1d/build_asset.py 里为每个训练场景的 env 配置生成训练布局；按上面的方案为每个综合等级和单维度诊断各生成一套固定评测布局，先用 scripted_demo 过滤，G0–G2 专家成功率 ≥ 80%。场景视觉 L3 的布局只放在保留场景里；还没建模的场景等它建好再生成。
5. 在 5090-2 的隔离目录（/data/robodojo-runs/）每个训练场景跑一次 scripted_demo seed 0：_result.json 的 eval_time ≥ 1、三路相机视频齐全；通过后再按 scripts/datagen/SKILL.md 批量采集。
6. 跑 python scripts/internal/task_inventory.py --format json --check 和 bash scripts/check.sh；提交配置、任务代码、专家、build_asset.py 改动、real2sim/tasks/g1d_bimanual_unscrew/registration.json 和 instructions.json。改共享资产库前先征得同意。
