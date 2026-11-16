# 资料夹放回三联资料架

登记入口为registration.json，资产绑定为rack_asset_binding.json，动作参数为motion.json。新资产Rigid/file_rack/00000外尺寸252×257×275 mm，目标为中槽slot=1。板厚、槽内净宽、质量和摩擦仍为估计。

资料夹沿用235×320×16 mm的源恢复模型。抓持的长边翻到上方，资料夹允许高出275 mm背板。入架路径从低前挡板的前上方开口进入，完整几何落在中槽XY净空中，最终底边必须支撑在架内底板上。资料架为独立自由刚体，禁止姿态写入或吸附约束。

原生任务类为task/RoboDojo/tasks/g1d_folder_return_to_rack.py。采集插件为scripts/datagen/plugins/g1d_folder_return_to_rack.py；它复用原资料夹专家的运动桥接、三路RGB、300 Hz接触子步、运动/碰撞审计和动作回放。新控制器及资料架遥测位于scripts/g1d/rack_native.py。

在当前Isaac Sim 5.1配套环境和原场景资产下，从仓库根目录生成独立布局。

```bash
python -m scripts.g1d.rack_layouts --env-cfg g1d_school --seed 52300
CUDA_VISIBLE_DEVICES=0 PYTHONPATH=.:XPolicyLab:third_party/IsaacLab/source/isaaclab python scripts/datagen/collect.py --task g1d_folder_return_to_rack --env-cfg g1d_school --seed 52300 --layout-ids 0 --output output/datagen/rack_probe --device cuda:0 --device_id 0
```

安装若使用专门的5.1 experience，给采集命令传`--experience`并指定现有配套kit文件。单GPU的Vulkan选择由eval入口按CUDA_VISIBLE_DEVICES数字索引绑定。仿真控制30 Hz、物理300 Hz；相机初始化按实际render_interval恢复匹配的渲染时钟。

默认动作配置联合考虑抓取与最终入架姿态。调试时可用RACK_MOTION_PROFILE指定独立候选JSON，包含抓取偏角、边缘偏移、夹紧帧数和预载；每个候选使用独立输出目录。修改动作方案仍须完整执行、独立审计和记录动作回放。

当前80项相关CPU测试及5个子测试通过。原生双指抓持、垂直抬升及原生升降辅助已完成约314毫米离桌抬升。携物转向曾在粗采样之间与资料架隔板干涉，关节空间搜索现对携物候选边执行完整扫掠，再进行完整运动序列认证。已从原生抓持位姿完整认证643控制步的关节引导携物路径，运行时按实际抓持重新扫掠并检查运动限值。GPU0执行绿幕场景完整入架，GPU1验证茶水间原生升降入场，GPU2验证不同握姿，GPU3保留关节搜索复验。辅助版本保留16维双臂和夹爪记录，另记升降米制状态与动作。完整原生执行、独立审计、记录动作回放与标准数据导出仍待完成，批量采集关闭。

RoboRSR Bench使用原有四任务、五场景布局，保留20组原生及标准QA通过记录和视频。资料架更新在既有资料夹任务内呈现，调试录像放入其回放版本列表。更新本任务时须保留四任务和二十组主矩阵，历史通过标志与证据记录按原版本保存。入口为/roborsr/dex1/?scene=school#task-folder。
