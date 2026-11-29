# 五项 Bench 专家迁移

运行目录为 `run_artifacts/bench_transfer_school_v2/`。该目录包含隔离运行副本、五场景 25 项极光 Lite 派发状态 `dispatch_state.json`、场景设定和原生记录。普通场景使用已登记的任务布局。学校统一使用实测 `real_scene4_v2`、新版站位和 0.758 m 桌高；任务物体保留原布局的平面位置和相对桌面高度。继续使用极光 Lite V7 的相机配置。

插架实际任务为 `g1d_folder_return_to_rack`，由 `rack_dex1_prior_native.Episode` 读取 Dex1-1 先验并使用极光 Lite 的几何和控制参数。新版学校首次运行加载了正确场景，但 18 组进场提案均未达到 IK 约束。下一版调整进场升降、腰姿、偏航与接近距离，保留既有插架动作及验收约束。详见 `results/bench_transfer/`。派发完成、原生完成和标准 QA 是独立状态。

归档通过标准 QA 的深圳极光 Lite 倒豆完整视频位于 `run_artifacts/bench_transfer_school_v2/qualified/shenzhen_aurora_pour/cam_third.mp4`，1607 帧。本轮新版学校的原生试验仍待通过，不沿用旧学校视频。
