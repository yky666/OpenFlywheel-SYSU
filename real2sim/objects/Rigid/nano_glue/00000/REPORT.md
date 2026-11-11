# 纳米胶实物孪生研究候选

资产：`Rigid/nano_glue/00000`。交付日期：2026-10-30（Asia/Shanghai）。登记：杨开元；建模与验证：Codex（用户委托）。
当前版本 `5f644898fc244b11b83668e12489e60aaff67d35e0745d9b178c9f8f4ba6b939`；旧版本与重确认依据见 `reconfirmation.json`，原始快照已备份。

## 结论与限制

已完成实测环体、贯通孔、分离显示/碰撞网格、纸芯照片印字与卷绕端面照片纹理。
实际项目工厂 CPU 落地/静置、通孔/实体阻挡、独立复载、非零运动复位、接触夹块抬升和释放通过；GPU 标准落地通过。
完整外观验收未通过，保留研究候选，未装共享库、未进入基础资产；摩擦、黏附、形变及机器人抓取未标定。
三张照片均为从上方拍摄，内壁近侧及被遮挡的下部印字无法完整核对，底面缺照片。
已观测印字仅覆盖内壁35–145°及各角度可见高度，其他区域用纸背纯色并明确记“缺照片”；不补画文字。
补拍需要：围绕整圈纸芯内壁的低机位照片（保持可识别的方位标记）、翻转后的底面、外侧卷尾近照。
当前三张对照为近似视角，未做相机标定；第二、三张的转动方位和印字不能逐字对应，不能视为外观通过。

## 实测尺寸核对

| 名称 | 实测 mm | 模型 mm | 误差 mm |
| --- | ---: | ---: | ---: |
| 外径 | 72.50 | 72.50 | 0.00 |
| 内径 | 38.77 | 38.73 | -0.04 |
| 高度 | 29.85 | 29.85 | 0.00 |

质量：91.8 g，模型0.0918 kg，实际工厂读回0.091799997 kg。
尺寸由各对应网格顶点计算；内径包含0.02 mm照片印字偏移。原点为完整可见包围盒中心，米制Z向上。
透明主体完整环形第一Mesh；碰撞为64个8顶点凸楔片，孔道不封盖，最窄碰撞通孔约38.723 mm。
支撑接触记为圆环，未用实体圆盘假代。

## 外观与来源

三张原图逐一SHA256和字节数核验；`reference/`原件保留。来源和仿真用途分别记录于`parameters.json`。
`textures/inner_print.png`由实物纸芯曲面柱面展开，移除宽尺度光照，不用通用绘制文字；1024×512像素，输出约27.5×17.2 px/mm，源图轴向约16.3 px/mm。
`textures/wound_top.png`取自首张实物环形端面并做椭圆径向校正，不程序绘制卷绕纹。
内壁印字独立`label_inner_observed`网格，纸芯背面为纯色不透明材质，不镜像印字。
手工拟合参数、标注范围、未观察区域和粗糙度/透射等未标定假设保留于贴图来源记录。
透明偏暖卷绕外观为照片目测拟合；纸芯物理厚度、胶层厚度保持未知，不另填估计尺寸或质量。

## 实际运行的物理与复用验证

- `SceneManager.instantiate_object_wrapper`项目工厂，冻结当前项目运行时代码于隔离目录`runtime/env`，PhysX CPU，dt=1/240 s。
- 落地静置：倾角0.00000468°，速度0.00000032 m/s，高度误差0.0000031 mm。
- 2 mm半径探针：中孔通过、胶卷实体阻挡、外侧空域通过；另有推块实体碰撞。
- 夹块代理：抬升49.9793 mm，持握2 s，滑移0.0207 mm，张开释放后落地。运动学夹块有0.25 mm受控预紧，非真实机器人或实测夹持力。
- 张开夹块阴性对照：夹块上移50 mm，物体留在地面，已通过。
- 实际注入非零位姿和六维速度后恢复保存姿态，速度清零并再次落稳；同进程第二实例和独立新进程加载均通过。
- GPU项目标准`check_object.py`退出0，倾角0°，z≈0.0149 m，速度约0.0001 m/s。
- 仿真摩擦沿用项目默认，均匀环体惯量为明确假设。未运行完整机器人任务或真实材料辨识。

原生报告：`preview/native_report.json`、`preview/independent_reload_report.json`；标准落地：`preview/check.json`。
历史`validation/v1-*`、`v2-*`、生成失败日志及一次USDZ重新打包后SHA变化的来源检查失败均保留；最终`v3-*`绑定本次模型SHA。
USDZ包装不是字节稳定构建：必须以最终产物哈希和绑定的报告核对，不以重新生成后旧报告证明新包。
静态验证：ruff 0.11.7、py_compile、object_names check通过；`bash scripts/check.sh`通过，91 passed、1 skipped、82 subtests passed。

## 全部指令名称

英文：
- roll
- nano glue roll
- clear nano glue roll
- clear hollow plastic nano glue roll
- clear hollow plastic nano glue roll with blue and white inner printing

中文：
- 胶卷
- 纳米胶卷
- 透明纳米胶卷
- 透明中空圆柱形塑料纳米胶卷
- 内壁带蓝白印字的透明中空圆柱形塑料纳米胶卷

## 产物与复现

`candidate/object.usdz` SHA256：`a3fc343eabcbbc67f38353348cd106036d2d9d27794a8ce0d58b2f10e1f6c9f0`。
`candidate/metadata.json`、`description.json`（含names）、`runtime_config.json`和照片贴图随包提供。
生成入口：`scripts/objects/make_nano_glue.py [RIGID_DIR]`；之后运行`object_names.py apply <物体根目录>`和`object_names.py check`。
原生验收：`check_nano_glue.py --asset <资产目录> --output <新结果目录> --device cpu`；独立进程重复同一入口。
GPU标准落地：`check_object.py <资产目录> --image-dir real2sim/objects`。
共享库和基础资产不变；平台仅关联研究候选并保留登记人署名。源码在独立短分支保存，推送状态见交付回执。
