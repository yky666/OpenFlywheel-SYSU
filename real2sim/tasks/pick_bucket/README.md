# pick_bucket 原生仿真预览 · 2026-11-03

状态：研究候选，整套物理验收未通过。按用户确认的“芒果入篮、提起、放回桌面并松手”实现。

- 实际引擎：RoboDojo / Isaac Sim 5.0，G1-D + Dex1，g1d_school，seed 0 / layout 0
- 原生结果：eval_time=1，success_rate=0.0；阶段轨迹见 native_trace.json
- 最后阶段：3/5；篮底最大离桌：0.04 mm；终态芒果在篮内：True
- 头部、左右腕视频均完整解码，640×480、30 FPS，57.10 秒
- CPU 检查：205 passed、4 skipped、82 subtests passed；首次检查缺失的 LFS 网格已从本机对象缓存恢复后复验

动作仅发送机械臂关节与夹爪指令；物体通过碰撞、摩擦运动。抓取附近的夹爪闭合只作为阶段候选，必须另外完成承重提起才能通过。
芒果包含性使用已加载的实际网格顶点，避免把外接盒不存在的角点当作物体表面。

视频：pick_bucket_head.mp4、pick_bucket_left_wrist.mp4、pick_bucket_right_wrist.mp4。
原生结果：native_result.json。几何、代码、登记、布局与视频 SHA256：report.json。

该版本为独立工作树中的预览；是否完成上线以主分支合并和平台部署为准。未进行批量采集；材料、摩擦、接触尚未实物标定。
