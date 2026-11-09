# Project Handoff

当前入口（2026-11-08）：分支 `chongzheng/objects-sand3d-render`（worktree `../RoboDojo-sand3d`，接在 [PR #194](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/194) 的 `cursor/sand3d-public-assets-2c62` 之上）：Sand3D 全量导入、渲染、平台登记。1970 件无关节候选 → 转换 1389 件 → 落地 + 渲染通过 967 件、待复核 422 件；1389 件都登记在平台「Sand3D」分组并发布了渲染和 `check.json`；`object_names.json` 补了全部 1389 件的中英三级名称；967 件通过的已 `asset_client.py submit`（用户自己的写 key，`5090-2:/root/.r2s_sand3d.key`），提交 `20261108-191828-ac429e`（2901 个文件）11-08 已批准，资产库 release 13，`r2s sync-assets` 后共享库有 967 个 `sand3d_*` 对象目录，平台 967 件 `in_library`、422 件待复核不在库。见「最近任务」第一节。

2026-11-06 分支 `chongzheng/cluster-slurm-pilot`：5090-10～15 搭成 Slurm 26.05.5 试点集群（类 PAI-DLC），代码与运维说明 `scripts/cluster/README.md`。**已上线运行**：5090-10 控制节点（slurmctld、slurmdbd+MariaDB、slurmrestd JWT、`robodojo-slurm-gateway` :6821），6 台 slurmd（cgroup v1 隔离，gres 8×rtx5090）；每台空数据盘 vdb 格式化挂 `/scratch`（作业目录、OBS 缓存），5090-10 NFS 导出 `/shared`（日志、代码包）；Aliyun 面板加 `/slurm` 页面与 `/slurm/api` 代理（`app.py` 注册 `slurm_bp`，备份 `app.py.bak.before-slurm-*`），经 `slurm-tunnel.service` 受限 SSH 转发到网关。**5090-10/11/12/14/15 有同事直接跑的 RoboDojo 评测占 GPU，已 DRAIN，只有 5090-13 接作业**，迁移后 `scontrol update ... state=resume`。测试用户 `demo`（UID 20001，组 rjob）。验证：本机/DSW(dsw-1)/网页三条路径提交 GPU 作业 COMPLETED；代码包、输入缓存复用与租约、失败退出码、取消、2 节点 RANK/MASTER 变量、输出路径越权拦截、伪造 JWT 拒绝（网关本地验签，slurmrestd `/ping` 不验签）；节点间 iperf3 单流 16、8 流 24 Gbit/s（无 RDMA）；`test_cluster.py` 5 passed，ruff 通过。**OBS 已接通**（11-06 下午，用户用自己的 AK/SK 从本机钥匙串跑 `obs_setup.sh`，西南-贵阳一 endpoint）：`demo` 作业从 `Public/z30078056/BetterWM/shortlane/`（102 文件 47 MB）下载 1 s、第二次命中缓存，输出上传 `Employee/demo/e2e/run1/` 并核对文件数；无 `--allow-public` 写 Public、写别人的 `Employee/` 在网关 400，`--allow-public` 写非空 Public 前缀在节点被拒（job 20），OBS 上该前缀仍是 102 个文件。没测往空 Public 前缀写（Public 不能删，避免留测试垃圾）。修复：obsutil 把加密后的 AK/SK 写进配置、解密材料放在旁边的 `.obsutilAppData/`（原来只有 root 能读），并在配置目录写临时文件，普通用户作业因此失败；现在 `obs_setup.sh` 把该目录设为 root:rjob 750/640，`robodojo-job` 每个进程把配置和该目录复制到私有 `/tmp/rjob-obs-*`（退出删除，epilog 清理超过一天的残留），`-cpd` 断点目录也放那里；已 `deploy.sh tools` 到 6 台并直接改好现有节点权限。下载测速（5090-12，obsutil）：默认 5 路 220 MB/s，16 路 768 MB/s（单个 2 GB 文件）；多文件 31 GB 在 32 路 4.66 GB/s、64 路 4.78 GB/s，所以 `robodojo-job` 的 cp 改为 `-p=32 -j=32`，作业实测 2 GB 输入 2 s。**`/obs/Public`、`/obs/Employee` 只读挂载已备好但未启用**：6 台装了 rclone v1.75.2（官网下载很慢，副本在 5090-10 `/scratch/shared/pkg/`）和 `robodojo-obs@.service`（rclone mount，gid rjob umask 027，块缓存 `/scratch/rclone-cache` 每个挂载 200G），rclone 要明文 key 而节点上的 obsutil 配置是加密的，**需用户从钥匙串再跑一次 `obs_setup.sh`** 写 `/etc/robodojo-cluster/rclone.conf`（root 600）并启动挂载，之后验证 `ls /obs/Public` 和读速。同日按用户要求扩到全部 15 台：另外 9 台（5090-1～6、rtx5090-162/180/138，同一 192.168.0.x 内网）已装 rclone（从 5090-10 临时内网 HTTP 拉，5090-5 有 HTTP 代理要 `--noproxy`）和服务文件，`obs_setup.sh` 默认对 15 台执行：这 9 台只写 rclone 配置和 `obs-mount.env`（`OBS_GID=0`、`--vfs-cache-mode off`：盘只剩 2.5–118 GB，5090-5 最紧），不装 obsutil 凭证；不影响 5090-2 的平台（不碰 `/opt/r2s-platform`、`/data/r2s-platform`）。随后用户选择两个挂载都可写：服务文件去掉 `--read-only`（集群 rjob 组 umask 007，另 9 台 root umask 077；空闲 ≥40 GB 的开 20 GB 写缓存，5090-5、rtx5090-162 等不缓存只能顺序写），`obs_setup.sh` 先在本机对 `Public/` 删一个不存在的键做探测：403 AccessDenied 才把 `/obs/Public` 挂成可写，204（key 能删）则写 `obs-mount-Public.env` 的 `OBS_RW=--read-only` 并提示补 IAM 拒绝删除策略，其他回答（如假 key 的 InvalidAccessKeyId，已测）直接退出不动主机。16:00 我用用户钥匙串里的 key 跑了 `obs_setup.sh`：探测 403 AccessDenied，15 台 `/obs/Public`（6 项）和 `/obs/Employee`（40 项）都挂上且可写。单文件读默认只有约 0.1 GB/s，加 `--vfs-read-chunk-streams 16 --vfs-read-chunk-size 32M` 后 5090-13 0.81、5090-1/5090-5 0.36 GB/s（24、32 路和更大块没再快），已更新服务文件并重启 15 台挂载；`cp` 1 GB 写入 0.4–0.8 GB/s，5–10 s 后 OBS 可见、内容一致。**这个 key 在整个桶都不能删除**（Employee/demo 也 403），所以挂载里 rm、mv、写临时文件再改名会报 I/O 错误；测试留下的 3 个 1 GB 文件 `Employee/demo/mount-test-ecs-5090-cb2-{0029,0030,0035-0004}/mt.bin` 删不掉，要有删除权限的账号清理。23:30 按用户要求把 **5090-10 改成登录兼调试机（类 DSW）**：`gpu` 分区（训练、默认）= 5090-11..15，新 `debug` 分区 = 5090-10（QOS debug：每人 4 卡、MaxTime 24 h、DenyOnLimit），5090-10 的卡已空、已 resume；`deploy.sh config` 新模式只推配置 + reconfigure。`add_user.sh`：家目录改 `/shared/home/<name>`（NFS root_squash，在 5090-10 的 `/scratch/shared/home` 建），`PUBKEY=` 写 authorized_keys，5090-10 上写 `user-<uid>.slice` drop-in（DevicePolicy=closed 只放 pts、8 核、64G）。新 `rdev [gpus] [hours] [cmd]`（srun --pty 到 debug），`slurm.py` 装成 `rjob`，在集群节点上默认直连网关 192.168.0.24:6821、无 token 时用 `scontrol token`。验证（demo 用我本机公钥从公网 `116.63.180.90:34152` 登录）：登录 shell 打开 /dev/nvidia0 被拒、NVML 失败；`srun`/`sbatch -p gpu` 在 5090-13 拿到 GPU；`rjob whoami/nodes/submit` 无 token 成功（job 24）；`rdev 2` 只见 2 卡，`rdev 5` 立即 QOSMaxGRESPerUser 拒绝。还没真人账号（等用户给姓名和公钥）；5090-11/12/14/15 仍 DRAIN。**未验证**：容器镜像（节点不通 Docker Hub/GitHub，作业用节点上的环境 + `--setup`）。11-09 按用户要求把 `/slurm` 改成**只读看板**（类 DLC 任务列表）：标签页全部/运行中/排队中/已结束、分区和搜索筛选、排队位次（分区内按 priority 降序、同优先级按提交时间）和中文原因、时长/时限、节点别名和中文状态，最顶上是可折叠的「怎么提交任务」（默认展开、绿色大标题，收起后浏览器记住；24 小时失败数不计取消的任务）；任务列表参照 DLC：名称下一行是 8 位定长作业号，加了优先级、节点数、CPU、内存（GiB）、重启次数和 GPU 资源效率（运行期平均利用率：`slurm_panel.py` 后台线程每 30 s 取网关 overview 和面板自己的 `/api/status`，按网关 `gpu_alloc`（`gres_detail` 的 IDX，11-09 在 5090-13 核对过与 nvidia-smi 序号一致）累加，存 Aliyun `.slurm_gpu_eff.json`，任务从列表消失时删除；同卡上 Slurm 之外的进程也算进去）；「怎么提交任务」的代码块有语法着色；看板和服务器面板首页都有「白天 / 夜间 / 跟随系统」切换（`localStorage` 键 `panel_theme` 两页共用，默认跟随系统；首页改动在 Aliyun `index.html`，备份 `*.bak.before-theme-*`，管理页 `admin.html` 未改）；去掉网页提交、日志、取消和管理员签发 token（网关 `/gw/v1/admin/token` 一并删除，`/slurm/api` 代理保留给本机 `slurm.py`）。网关 `job_view` 加 `priority`、`node_view` 加 `partitions`，网关提交的作业 `HOME` 改成 `/shared/home/<user>`（原来是不存在的 `/home/<user>`）。新 agent skill `scripts/cluster/SKILL.md`（rdev/sbatch/rjob、配额、环境、/obs 不能删除、agent 守则）：`deploy.sh tools` 装到 5090-10 `/shared/skills/robodojo-slurm/`，`add_user.sh` 给新账号链进 `~/.claude`、`~/.codex`、`~/.cursor` 的 skills 目录（demo 已手动链好），看板 `/slurm/skill.md` 可下载（Aliyun 上 `slurm_skill.md`）。Aliyun 首页 `templates/index.html`（不在仓库）顶栏「管理面板」左边加「Slurm 看板」按钮，备份 `*.bak.before-slurm-link-20261109-095645`、`*.bak.before-board-20261109-095645`。验证：ruff、`test_cluster.py` 5 passed；`deploy.sh tools` 后网关 active；首页、`/slurm`、`/slurm/skill.md`、`/slurm/overview` 均 200；demo 提交 3 个 4 卡 sleep 任务，看板显示 2 个运行、1 个「第 1/1 位 · 等待空闲 GPU」，截图核对后已取消。5090-11 此时在 Slurm 里是 `DOWN+DRAIN+NOT_RESPONDING`（slurmd 不响应，原因未查）。**5090-13（唯一接作业的训练节点）上有 Slurm 之外的 root 进程占着全部 8 卡**（11-09 10:05：`/data/wuruihan/gpu_hold/hold.py` 两个已跑 15–24 h，`/scratch/clip3_lambda_sweep_20261109/*/worker.py` 6 个已跑 7 h，每卡 24–27 GB），Slurm 仍把它当空闲，排进来的作业会与它们抢卡；没动它们，等用户决定是否 drain。

本次整理：`codex/three-way-branches-20261105`，整合 PR #177 外观和 #178 增强倒豆已提交版本；保留其他工作区未提交内容。冲突处理中保留主线 H20 逐个启动/超时重试，同时加入不稳定布局跳过；启动失败不能跳过未录制布局。导出跨场景按 env_cfg 区分重复布局；DLC priority 保持默认 9 的兼容性。只做 CPU 验证，不运行 GPU、训练作业或部署。验证：完整 scripts/check.sh 279 passed、4 skipped、82 subtests passed；37 个 Python 文件 ruff/格式通过；真实 G1-D 网格外观专项 8 passed；采集、导出与 DLC 参数专项 20 passed。新增启动失败重试/成功空录制跳过、跨场景同坐标去重、DLC 任务配方往返和默认 priority 兼容回归。没有重跑来源 GPU 数据或训练。CI 新增原始 g1d_v4 LFS 网格拉取，避免四项外观几何检查在 CI 中因指针文件被跳过；本机六个实际网格已核验并跑通专项。后续入口：PR #178 的任务/采集说明及 dataset registry；开环回放、ModelScope 发布仍按来源状态保留，不宣称本次完成。

更新时间：2026-11-09
2026-11-09 凌晨分支 `chongzheng/rsi-beans-plus-failures`（worktree `../RoboDojo-bp-failures`）：两份 OpenWAM 6k（plus / narrow）在倒豆 Plus 九个基准上评测完（各 961 个有效回合），平台 18 条评测记录和头部相机回合视频已发布；Plus 失败归因报告 `docs/pour-beans-plus-failures-20261109.md`，下一轮 500 条配方 `scripts/datagen/recipes/g1d_pour_beans_plus_r1_500.json`（布局生成器 `recipe` 模式、配方生成器、采集插件 `g1d_pour_beans_plus_v2`）。见「最近任务」第一节。
2026-11-06 夜分支 `chongzheng/datagen-beans-plus-narrow`（worktree `../RoboDojo-cup-or-mug-control`）：`g1d_pour_beans_plus_1000` 的窄泛化对照组 `g1d_pour_beans_plus_narrow_1000`（采集轮次 `g1d_pour_beans_plus-r2`）采完、导出、审计、发布，`pour_beans_plus_layouts.py` 加 `narrow` 模式。见「最近任务」第一节。
2026-11-06 晚分支 `chongzheng/scenes-office-desk-wood`（同一 worktree `../RoboDojo-office-photo`）：办公室第三版：L 形办公桌分两层（靠窗侧柜台面 0.60、下面是柜子），桌面木纹贴图，桌上篮子换成资产库 `Rigid/basket/00000`，p0 叠图近端桌沿对齐，西墙（门）西移 0.40 m（[PR #190](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/190)）；资产库提交 `20261106-215349-04078f` 待审核。见「最近任务」第一节。
2026-11-06 傍晚分支 `chongzheng/scenes-office-desk-window`（同一 worktree `../RoboDojo-office-photo`）：办公室第二版：用户指出任务桌旁的办公桌仍没靠窗、门边椅子穿模，并补拍两张照片：办公桌顶到东窗，加 L 形侧桌、小边几和窗端摆件，椅子挪开；资产库新提交 `20261106-163913-797820` 取代 `…-a3fcfc`。见「最近任务」第一节。
2026-11-06 分支 `chongzheng/scenes-office-photo-layout`（worktree `../RoboDojo-office-photo`）：办公室 `real_scene1_office` 按照片重新对齐：撤销 10-29 的 `ROOM_SHIFT`，办公桌回到窗边；蓝杯、黑纸杯换成资产库高精度孪生，纸巾包、毛绒玩具细化；新房间已提交资产库 `20261106-152222-a3fcfc` 待审核，批准后 `ssh 5090-2 r2s sync-assets`。见「最近任务」第一节。
本会话分支：`chongzheng/bench-pour-beans-plus`（worktree `../RoboDojo-bench-beans-plus`，[PR #183](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/183)）：倒豆子 Plus 的分级泛化测试基准（README §三：G0–G3 + 单维诊断，325 个布局，seed 1320–1328）已过滤、冻结，平台建了 9 个测试基准；布局在资产库待审核（「最近任务」第一节）。
2026-11-06 分支 `chongzheng/platform-watermark`（worktree `../RoboDojo-watermark`；子模块 worktree `../BanzhiFlywheelWeb-watermark`）：用户要求平台全部页面加斜着的「姓名 + 账户名」水印。登录后全屏铺一层平铺的 SVG 水印「`ME.name` `ME.username`」（灰色 16% 透明度，-24°，`z-index: 2000` 盖过抽屉、大图和图表提示，`pointer-events: none` 不挡点击，打印也保留）；退出登录 / 会话过期回登录页时隐藏，改显示名随 `renderNav()` 更新（[BanzhiFlywheelWeb#9](https://github.com/Zheng-Chong/BanzhiFlywheelWeb/pull/9) 合并 `8984e6f`，只改 `index.html`）。**11-06 14:1x `split.sh gateway 8984e6f` 已上线**（之前线上是 `423294c`，即上一个 main），网关返回的页面已含水印代码；本仓只升子模块指针。验证：内联脚本语法、`test_dataset_catalog.cjs`、子模块 CI；本地静态预览模拟 `/api/me`，日间 / 夜间截图核对水印可见不遮挡。本机没 pytest，完整 `scripts/check.sh` 由 CI 跑。用户已打开的页面要刷新才有水印。水印是前端的，能被开发者工具去掉，只起提醒和追溯截图的作用。
同日另一会话分支：`fredrichie/docs-readme-zh`（worktree `../RoboDojo-readme-zh`，变基到 `origin/main@f401203`）：用户要求把 README 改成正式、规范的中文。按现有范围重写结构：项目简介、整体流程（各环节与 SKILL 文档对照）、当前进展（本体含四套灵巧手和极光 Lite、5 个场景、物体资产、20 个 G1-D 任务（含 `g1d_pour_beans_plus`）、数据与评测、RSI）、安装、使用指南、平台（拆分架构、权限、本地开发）、仓库结构、协作规范、研究规划、已知问题、文档索引；原末尾零散的湿巾袋、柔性资产、四手核验小节并入正文。修正过时内容：克隆地址改为 `Zheng-Chong/BanzhiFlywheel`；「小改动直接提交 `main`」改为 CLAUDE.md 的 worktree + 短分支规则；共享资产库以 `dsw-1` 长期资产库为正本、去掉旧的手动拷贝流程；平台旧的「五块页面」表换成现在的仿真平台 / 数据平台板块。只改文档，不涉及代码。验证：README 内相对链接逐个确认存在，`git diff --check`、`task_inventory.py --check` 通过；未跑 GPU。
同日另一会话分支：`chongzheng/platform-users-pending-dot`（worktree `../RoboDojo-users-dot`）：有自助注册待审核时，右上角「成员管理」图标显示红点（悬停/读屏写待审核人数）；系统管理员页面可见时每 60 秒、以及「同步项目数据」时重读 `/api/users`，新注册不用刷新页面，通过审核后红点立即消失（[BanzhiFlywheelWeb#8](https://github.com/Zheng-Chong/BanzhiFlywheelWeb/pull/8) 合并 `423294c`，只改 `index.html`，上线只需 `split.sh gateway 423294c`）。验证：内联脚本语法、`test_dataset_catalog.cjs`、本地静态预览注入 1 个待审核账号看到红点；本机没有 pytest，完整 `scripts/check.sh` 由 CI 跑。
本次分支：`chongzheng/datagen-beans-plus-modelscope`（worktree `../RoboDojo-beans-plus`，基于 `origin/main@0abd2df`）：`g1d_pour_beans_plus_1000` 上传 ModelScope 私有仓库 `ChongZheng/g1d_pour_beans_plus_1000`（revision `326016a7`，`dsw-1` 登录账号是 `ChongZheng`），`upload.py verify` 188 个文件大小和 sha256 一致；`upload.py` 不再把 modelscope 1.40 写进数据集目录的 `.ms_upload_cache` 算成缺失。11-05 15:07 `r2s deploy 0abd2df`（含 PR #177、#178），平台的采集数据里有 `g1d_pour_beans_plus_1000`，但还没有哪个平台数据集（`simdataset`）收它，要仿真平台管理员建。**部署前线上是另一会话未合并的 `2308764`（`g1_d_jiuhuashan` 标定版 G1-D），被这次部署换掉了，那边合并后要重新部署。**验证：本机 `bash scripts/check.sh origin/main` 279 passed、4 skipped（按 CI 装了四只手的临时资产库）；没跑 GPU。见「最近任务」倒豆子 Plus 一节。
同日另一会话分支：`chongzheng/robot-g1d-chassis-trim`（worktree `../RoboDojo-chassis-trim`，[PR #177](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/177)）：G1-D 按实机补黑色件（只用于显示）：底盘前面板、凸出的底部防撞条、激光雷达，肘关节端盖，所有 G1-D 版本都画前臂黑环；封面渲染不再把底盘埋进地板；同一会话 11-04 晚把四只灵巧手版本部署进本体管理（`r2s deploy 231eb87`、登记名称、封面）。见「最近任务」第一节。
上一分支：`codex/three-way-branches-20261104`：核对三端分支，补齐已落地主线功能的合并历史；新增 RSI 多维组合出题及独立刚体豆变体。旧任务和最新平台子模块 pin 保留；不部署，不改共享资产。本机按用户约定不运行 GPU。验证：完整 CPU 检查 256 passed、4 skipped、82 subtests passed，14 个改动 Python 文件 ruff 和格式通过。刚体豆使用独立变体，豆子包仍未入共享库，来源 GPU 结果只作历史证据。
上次整合分支：`codex/merge-open-prs-20261104`：审查整合 #145、#167、#169、#144、#168；保留灵巧手有限资格与 pick_bucket 原生 0/1 的研究候选状态。主线原有平台拆分、资产入库和部署记录保留；本次不部署、不改共享资产。DSW 恢复增加 SHA256 校验，拒绝损坏 blob；验证：完整 CPU 检查 252 passed、4 skipped、82 subtests passed（补齐 XPolicyLab 固定版本的 CPU 加载器后复核）；65 个改动 Python 文件 ruff/格式检查；四套 274 个 LFS 网格与安装 SHA256 校验通过；DSW 恢复损坏副本/源 blob 回归通过。未重跑 GPU（本机无 GPU，按用户约定）；未部署。下一入口：scripts/dexhands/FOUR_HAND_VALIDATION.md、real2sim/tasks/pick_bucket/README.md、scripts/dsw/。
本会话最后一个分支：`chongzheng/platform-ds-curation`（同一 worktree，11-04）：用户要求巡检也管「缺实测」和新组的元数据。PATROL.md v1.4：每天第一轮算实测缺口写进 `latest.json` 的 `gaps`（`missing` episodes/hours/both，`reason` not_downloaded/queued/scanning/unsupported/no_fps/not_trajectory/needs_human）；缺 Episode、`existing`、格式读得了、≤5000 GB 的自己加 `rescan`（`rescan_by: patrol`，每天 ≤3，先备份登记）；没有 `templateId` 的组（页面内置目录外的，现在 25 个新组）用数据集管理员写 key 经 `/api/items?kind=dataset` 补 `org`/`desc`/`url`/`f`（GET 后只补缺的字段再整条 PUT，**不写 `episodes`/`hours`/`gb`**，否则盖掉盘点合计；标签只用 `DS_FACETS` 取值），每天 ≤10 组；发布方声明的数字写进登记的 `declared`，`ds_apply.py` 新增 `add_declared` 带进没有 `declared` 的组（规则同页面校验，`test_ds_apply.py` 覆盖）。页面：扫描进度卡片（管理员可见）下多一个折叠的「N 组缺本地实测」表（[BanzhiFlywheelWeb#7](https://github.com/Zheng-Chong/BanzhiFlywheelWeb/pull/7) `660d12e`），`datasets.py` 只放行已知取值、最多 200 条（`test_split.py`）。**待用户**：用一个数据集管理员账号建写 key，放到 `dsw-1:/root/.r2s/ds_patrol.env`（`R2S_URL=…`、`R2S_API_KEY=…`，600）；把 v1.4 交给巡检 agent。
同日上一分支：`chongzheng/platform-ds-rescan`（同一 worktree）：清单里 31 组只有发布方声明的「官方」数字（本地未知）。11 组本地没下载（下载并登记后巡检自动扫）；3 组扫描中或只有资产（lingbot、RoboCasa、VLAC）；16 组在盘上、但补登记时记成 `existing`、协议不重扫。逐个看了格式，只有 4 组能扫出本地数字，已在 `dsw-1` 的 `_incoming` 登记里加 `rescan`、`priority`、`scan`：RoboMIND-Sim-ActionWM-Mismatch-2K（`dir hdf5`，18 GB）→ DexMimicGen（`dir hdf5 generated/`）→ RDT（`archive rdt_data.tar.gz.*`，696 GB）→ RoboMIND (v1.0)（`archive benchmark1_0_compressed/*/*.tar.gz.part-*`，约 12 TB，只扫 v1.0 目录，1_1/1_2 不算这个组）。RoboMIND v1.0 的分卷后缀 `.tar.gz.part-aa` 原来认不出，`ds_scan.py` 的 `SPLIT` 加上了（`dsw-1:/root/ds_scan.py` 已同步，备份 `.bak-20261104`）。PATROL.md v1.3：`rescan` 排在新登记之后、按 `priority`，`summary.json` 在就不再排；可选 `scan` 字段原样给 `ds_scan.py` 参数；扫描名加引号。**其余 12 组扫了也没用，保留「官方」**：BiPlay 是 RLDS tfrecord（`ds_scan.py` 不支持）；OmniWorld-EgoDex/HOI4D/RH20T 本地只有标注、RoboInter-Data 只有 README；MotionMillion 是动捕，InternData-N1、IROS-Nav、VL-LN-Bench 是导航（只记原始数）；RoboMIND2.0 各子集、OpenAoE、EgoMimic 本地已有条数，缺的是时长，重扫补不出：EgoMimic 的 HDF5 只有 `num_samples`、没有帧率（核对过）；RoboMIND2.0 的 `trajectory.hdf5` 每帧有整秒精度的 `timestamp`，可以按首尾差算时长，但 `ds_scan.py` 现在不读（要补就给 `h5_summary` 加这条，再给这些子集加 `rescan`，约 92 TB、几十万个文件只读头）；OpenAoE 是视频；OmniWorld-EpicKitchens 是视频压缩包，`ds_scan.py` 不算视频时长。巡检 agent 需要拿到 v1.3。
同日上一分支：`chongzheng/platform-ds-card-tidy`（同一 worktree）：用户要求去掉清单下的「统计口径」（盘点 `method` 文字不再显示）；「盘点与 OSS 扫描进度」收起时文字贴底（`.card-h` 没有下内边距），改成上下对称（[BanzhiFlywheelWeb PR #6](https://github.com/Zheng-Chong/BanzhiFlywheelWeb/pull/6) 合并 `93c6e62`，**11-04 15:2x `split.sh data` / `gateway 93c6e62` 已上线**；本地静态预览核对过对齐）。扫描进度卡片管理员仍可见，用户没决定要不要移到「看板」或去掉。
同日上一分支：`chongzheng/platform-ds-status-admin`（同一 worktree）：清单下的统计口径长文字收进默认折叠的「统计口径」，「盘点与 OSS 扫描进度」卡片和状态接口里的扫描 / 巡检明细（含本地路径）只给数据平台管理员（[BanzhiFlywheelWeb PR #5](https://github.com/Zheng-Chong/BanzhiFlywheelWeb/pull/5) 合并 `c643aee`，**11-04 15:2x `split.sh data` / `gateway c643aee` 已上线**，原 `ef2697c`；用户 15:12 截图里还是 14:55 前的旧页面，要强制刷新）。
同日上一分支：`chongzheng/platform-ds-catalog-live`（worktree `../RoboDojo-ds-patrol`）：「具身数据清单」跟上 `/mnt/data/datasets`：老目录补登记、新数据集自动建组、清单随盘点文件自动刷新、去掉「仅作示意」（[BanzhiFlywheelWeb PR #4](https://github.com/Zheng-Chong/BanzhiFlywheelWeb/pull/4) 合并 `ef2697c`，**11-04 14:5x 网关和数据后端已上线**；「最近任务」第一节）。
同日上一分支：`chongzheng/platform-ds-patrol`（同一 worktree）：公开数据集统一下载到 `/mnt/data/datasets` 后由巡检 agent 定时扫描、写进盘点，协议 `scripts/datasets/PATROL.md`；数据平台「盘点与 OSS 扫描进度」显示巡检状态（[BanzhiFlywheelWeb PR #3](https://github.com/Zheng-Chong/BanzhiFlywheelWeb/pull/3) 合并 `99e7d47`；「最近任务」第一节）。
上一会话分支：`chongzheng/platform-assetstore-admin-only`（worktree `../RoboDojo-assetstore-admin`，基于 `origin/main@e9caa3f`）：「资产 · 资产入库」页面和入库记录只给仿真平台管理员，其他账号只看自己的提交（[BanzhiFlywheelWeb PR #2](https://github.com/Zheng-Chong/BanzhiFlywheelWeb/pull/2) + 本仓 [PR #165](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/165) 合并 `df917d1`；**11-03 19:4x 三处都已上线**：`r2s deploy df917d1`、`split.sh data` / `gateway 4b97377`）；「最近任务」第一节）。
上一会话分支：`chongzheng/objects-names-all`（worktree `../RoboDojo-names-all`，[PR #164](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/164) squash 合并 `e9caa3f`，随 `df917d1` 部署到 `5090-2`）：共享库全部 2860 件物体和平台上只登记、没进资产库的 228 件（RoboDojo 官方、NVIDIA SimReady、AgiBot GenieSim、Real2Sim、积木库）都写了大类 + 中英 3 级指令名称；共享库的 2653 个 `description.json` **11-03 已入资产库 v3 并同步到 `5090-2`**（提交 `20261103-181130-d38dc2`；「最近任务」第一节）。
本次整合分支：`codex/merge-ready-branches-20261103`：倒豆历史、毛巾 PR #104 与办公室 Eps380 PR #112，见「可整合分支收尾」。
上一资产整合分支：`codex/merge-object-assets-20261103`（worktree `~/.codex/worktrees/robodojo-object-assets-20261103`）：5 条物体资产分支整合及分支清理，见「物体资产分支整合」。
上一会话分支：`chongzheng/platform-web-split`（worktree `../RoboDojo-web-split`，基于 `origin/main@bdfb1ab`）：平台页面、网关、账号、数据平台后端和长期资产库拆到私有仓库 [BanzhiFlywheelWeb](https://github.com/Zheng-Chong/BanzhiFlywheelWeb)，主仓用子模块 `BanzhiFlywheelWeb/` 引用（[PR #162](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/162) 合并 `66800f0`，**11-03 16:5x 三处都已上线**；「最近任务」第一节）。
上一会话分支：`chongzheng/platform-bench-level-derived`（worktree `../RoboDojo-bench-group`）：测试基准的「级别」改成按泛化各维度档位自动算出（[PR #152](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/152)，**11-03 网关已上线 `c65b9b7`**；「最近任务」第一节）。
同日另一会话分支：`chongzheng/platform-bench-jobs-brief`（主仓 `RoboDojo`）：测试基准列表「任务条目」最多显示 5 条，超出显示 `… 共 N`（「最近任务」第四节）。
上一会话分支：`chongzheng/platform-bench-repeats`（worktree `../RoboDojo-model-slim`）：基准定义 `repeats`/`expert`、提交评测可检索下拉（[PR #150](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/150)，**11-03 已上线 `b32df4d`**；「最近任务」第二节）。
同日另一会话分支：`chongzheng/platform-robodojo-official`（worktree `../RoboDojo-bench-group`，基于 `origin/main@4abe9f9`）：RoboDojo 官方测评录成测试基准 `robodojo@v1`，官方训练数据录成数据集 `robodojo@v1`（[PR #148](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/148)，**11-03 已上线 `9e935a9`**，只部署了 `5090-2` 后端；「最近任务」第一节）。
同日另一会话分支：`chongzheng/platform-eval-wiz-one-step`（同一 worktree）：提交评测去掉训练数据集选择与详情，模型+基准一页完成（「最近任务」第二节）。
上一会话分支：`chongzheng/platform-model-version-edit`（同一 worktree）：版本号显示加 `v` 前缀；详情「编辑」时各版本也可改（[PR #146](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/146)，**11-03 已上线 `7c3aa50`**；「最近任务」第一节）。
上一会话分支：`chongzheng/platform-model-version-form`（同一 worktree，基于 `origin/main@40655f6`）：发版抽屉的版本号自己填（如 1.1.0.post）、「短名」改「版本标题」、权重填 DSW 路径（`/mnt/data`、`/mnt/workspace`）、训练数据从数据集里选（[PR #136](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/136)，**11-03 已上线 `3a90e1a`**；「最近任务」第一节）。
同日另一会话分支：`chongzheng/platform-state-guard`（worktree `../RoboDojo-asset-gate`）：`5090-2` 的平台数据库和状态目录每小时备份到 `dsw-1` 的 NAS，平台的回合目录移进状态目录（只能 `r2s publish`），定时同步补回被删掉的已入库资产（「最近任务」第二节）。
同日另一会话分支：`chongzheng/platform-model-register-slim`（worktree `../RoboDojo-model-slim`，基于 `origin/main@66a7a1a`）：登记模型只填显示名称、模型 ID、模型介绍，去掉框架，第一个版本改到登记后在详情里发（[PR #132](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/132)，**11-03 已上线 `a98a619`**；「最近任务」第五节）。
同日另一会话分支：`chongzheng/user-register-approval`：自助注册（中文全名、小写全拼用户名、密码），系统管理员在成员管理通过后才能登录（「最近任务」第四节）。
同一会话前一个分支：`chongzheng/platform-asset-gate`：平台各处（布局、干扰物、随机化可选项、`/file`、物体描述和渲染图）只认已入库的资产，`5090-2` 每 10 分钟检查资产库新版本并同步（「最近任务」第三节）。
上一会话分支：`chongzheng/platform-eval-external-data`、`-hide-imported`、`-gen-text`、`-verify-live`（同一 worktree）：线上 8 个测试基准补写泛化、`pour_half@v1` 弃用、补两个单份数据集；提交评测可选「平台外的数据」、数据集按采集数据名自动选、不列导入的版本、Prompt 泛化只写档位（[PR #125](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/125)、[#126](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/126)、[#127](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/127)，**11-02 22:3x 已上线 `69ee772`**；「最近任务」第六节）。
上一会话分支：`chongzheng/platform-eval-benchmark-prompt`（worktree `../RoboDojo-eval-prompt`，基于 `origin/main@c3b433e`）：模型评测改成「模型版本 + 训练数据集 + 测试基准」，泛化随基准创建时定，取消分派，生成测试 Prompt 由提交人自己运行（「最近任务」第一节）。[PR #123](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/123) 已合并 `319da6e`，**11-02 21:5x 已上线**（网关 + 5090-2 后端）。
同日另一会话分支：`chongzheng/platform-asset-store-dsw`（[PR #121](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/121)，已合并 `120853b`）、`chongzheng/platform-asset-store-import`（PR #122）、`chongzheng/platform-asset-store-live`（worktree `../RoboDojo-asset-store`）：长期资产库放到 `dsw-1` 的 NAS（每次入库备份到 OSS），新资产只能用 API key 提交、网页审核后入库，`5090-2` 的共享库用 `r2s sync-assets` 从它同步，平台只显示同步过来的已入库资产；网关记录每次网页修改和每个 key 请求（「最近任务」第一节）。**11-03 00:25 已全部上线**：资产库 v1 = `5090-2` 共享库原样导入，`5090-2` 同步到 v1，平台 0 个物体被标「未入库」。
同日另一会话分支：`chongzheng/platform-bench-group`（worktree `../RoboDojo-bench-group`，基于 `origin/main@7d6c74c`）：测试基准列表一个基准一行，显示最新启用版本和「共 N 版」（[PR #117](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/117)，已合并 `72ca8d2`、网关已部署；「最近任务」第二节）。
同日另一会话分支：`chongzheng/task-blocks-atomic`（[PR #105](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/105)，已合并、已部署 `3d150d8`）、`chongzheng/task-blocks-pattern-r2`（worktree `../RoboDojo-atomic`）：积木加 6 个原子任务、照图搭积木扩到 10 个造型（彩色、干扰积木），各采 100 条进「积木」数据集（「最近任务」第四节）。
同日另一会话分支：`chongzheng/platform-model-charts`（worktree `../RoboDojo-model-registry`，基于 `origin/main@9c4bf42`）：线上已有的 19 条模型评测整理成 7 个模型、各自的版本；模型详情加各版本成功率折线图，测试基准详情加各模型对比折线图（「最近任务」第一节）。
上一会话分支：`chongzheng/platform-model-registry`（同一 worktree，PR #106、#107 已合并、已上线 `68063e4`）：仿真平台「评测」板块加「模型管理」：评测前先登记模型，每个版本写较上一版本的差异、推理代码、权重（只收 PAI OSS 路径），提交评测改成选模型和版本（「最近任务」第二节）。
同日另一会话分支：`chongzheng/sim-throughput`（worktree `../RoboDojo-sim-throughput`）：`5090-2` 上仿真评测和数据生成的瓶颈排查与提速：每卡 4 个 worker、按布局小块派发、每个进程只用一张卡、只渲染 3 路相机（「最近任务」第二节）。
同日另一会话分支：`chongzheng/platform-qa-layout`（worktree `../RoboDojo-data-platform`）：数据质检页的左栏和回合列表改得简洁：人话名称、进度条、只显示会变的信息（「最近任务」第三节）。
上一会话分支：`chongzheng/platform-sim-datasets`：仿真平台「数据」下加「数据集」页（多个任务的采集数据组成，有版本），质检改成数据集 → 采集数据两级（「最近任务」第四节）。
同日另一会话分支：`chongzheng/platform-data-platform`、`chongzheng/platform-data-pages`（worktree `../RoboDojo-data-platform`）：产品栏的「数据集」板块改名「数据平台」（PR #93，已上线），数据平台加「看板 · 数据集 · 质检 · 查询」页面导航，三页先占位（「最近任务」第五节）。
上一会话分支：`chongzheng/platform-nav-groups`：仿真平台导航分成资产、数据、评测三个板块（「最近任务」第三节）。
上一会话分支：`chongzheng/platform-task-status-filter`：任务定义页加「状态」筛选（「最近任务」第四节）。
上一会话分支：`chongzheng/platform-qc-datasets`（worktree `../RoboDojo-qc`）：「数据质检」按数据集分层，新采的四个数据集进质检（「最近任务」第五节）。
上一会话分支：`chongzheng/task-blocks-sort-collect`（worktree `../RoboDojo-blocks-sort`）：两个分拣任务登记锁定、各采 100 条、测试基准 `block_sort@v1` 和脚本专家基线（「最近任务」第六节）。
同日另一会话分支：`chongzheng/platform-split-apikeys`（[PR #85](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/85)，已合并 `81fb5f9`），收尾文档 `chongzheng/platform-split-live`（worktree `../RoboDojo-platform-split`）：平台 API key（每个账号自建，读 / 写、禁删、只改本账号的记录），平台拆成阿里云网关 + `5090-2` 仿真后端 + `dsw-1` 数据集后端，**11-01 18:13 已上线**（用户确认整体切换；「最近任务」第六节）。
同日另一会话分支：`chongzheng/beans-other-tasks`（worktree `../RoboDojo-benchmarks`）：其他倒豆任务换新豆子、基准 v2、EWAM 预训练权重在倒半杯 L0 上的评测（「最近任务」第七节）。
同日另一会话分支：`chongzheng/task-blocks-ingest-sort`（worktree `../RoboDojo-blocks-ingest`）：搭积木任务入库（平台定义锁定、第 1 轮采集 100 条、测试基准 `block_pattern@v1` 和脚本专家基线），新任务按卡片分拣积木（颜色、形状两个变体），见「最近任务」第八节。
上一会话分支：`chongzheng/beans-real-flow`（worktree `../RoboDojo-benchmarks`）：按真机 G1D-PourBeansEps380 标定仿真红豆（「最近任务」第九节）；同日上午 [PR #81](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/81) 登记任务只要示例视频、去掉 `g1d_` 前缀（已合并、已部署 `cb0c448`）。
上一会话分支：`chongzheng/pour-half-flow`（[PR #78](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/78)、[#80](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/80)，已合并、已部署 `98309d8`）：真机倒半杯的任务定义 → 采集轮次 → 小批量采集 → L0 孪生评测（「最近任务」第十节）。
上一会话分支：`chongzheng/platform-task-video`：登记任务只要示例视频和名称，定义由 coding agent 看视频起草、用户确认后锁定（「最近任务」第九节，已合并、已部署）。
上一会话分支：`chongzheng/task-block-patterns`（worktree `../RoboDojo-block-patterns`，变基到 `origin/main@5947f0c`）：新任务 `g1d_build_block_pattern`，照着桌上的图案卡用原木积木搭小房子 / 牌坊 / 拱桥，带脚本专家，图案卡和布局已装共享库（「最近任务」第六节）。（[PR #74](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/74)、#75、#76，已合并、已部署）
更早（同日，worktree `../RoboDojo-benchmarks`，都已合并、部署）：[PR #71](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/71) 测试基准、[PR #72](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/72) 任务定义与采集轮次、[PR #73](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/73) 登记向导重排（「最近任务」前几节）。
上一会话分支：`chongzheng/assets-g1d-archives`（worktree `../RoboDojo-g1d-archives`，基于 `origin/main@84369b8`）：仓库里的压缩包全部移到 GitHub Release，登记在 `real2sim/ARCHIVES.md`；同事的标定工具包 V2 和标定版 URDF 解压入库；`check.sh` 拒绝新增压缩包和大的非 LFS 文件（「最近任务」第一节）。
上一会话分支：`chongzheng/objects-block-colors`（worktree `../RoboDojo-block-colors`，基于 `origin/main@84369b8`）：积木形状和颜色解耦：11 种形状各一个类别，`00000` 原木色（木纹贴图），`00001–00007` 是 7 种漆色变体，共 88 件，已装积木库（「最近任务」第二节）。
更早会话分支：`chongzheng/objects-block-library`（worktree `../RoboDojo-block-library`，基于 `origin/main@8e4fe70`）：用户说积木不该放在「Real2Sim 实物孪生」，单独建积木库：磁盘上新增物体库 `Assets/Object/Blocks/`，平台上新建资产库「积木库」；已部署（`61e6cfc`）并搬好共享库。
更早会话分支：`chongzheng/objects-wooden-blocks`（[PR #66](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/66)，已合并、分支已删）：按商品图建了彩色实木积木 11 件 `Rigid/wood_block_*`。
更早会话分支：`codex/merge-rsi-chain`：整合 OpenWAM RSI 训练、LeRobot 发布、启动审计和考试分支。原有任务与运维状态保留，详见「最近任务」。
更早会话分支：`chongzheng/platform-prompt-variants`（worktree `../RoboDojo-prompt-variants`）：物体建模 prompt 加「泛化」一节，见「最近任务」第三节。
前一会话分支：`codex/branch-housekeeping`。整理分支引用和收尾规则，完整清单及恢复方式见 `docs/branch-housekeeping-20261031.md`。未合并任何 GPU/仿真功能，保留主工作区和所有未提交文件。
上次会话分支：`chongzheng/merge-open-prs-1031`：处理开着的 6 个 PR（仓库已改名 `Zheng-Chong/BanzhiFlywheel`，旧地址自动跳转）。[#45](https://github.com/Zheng-Chong/RoboRSR/pull/45)（倒豆评测记录）、[#48](https://github.com/Zheng-Chong/RoboRSR/pull/48)（GenieSim 资产导入，顺带修了 `geniesim.py` 两处 ruff UP038）、[#53](https://github.com/Zheng-Chong/RoboRSR/pull/53)（yky666 的柔性布片 / 软块生成与检查）依次合并 `main`、解决冲突、CI 通过后合并（`9400e29`、`b195c9c`、`efe3cdf`），三者的记录是「最近任务」前三节。[#46](https://github.com/Zheng-Chong/RoboRSR/pull/46)、[#49](https://github.com/Zheng-Chong/RoboRSR/pull/49) 的内容早已经 `ce6c434` 进了 `main`，已关闭。草稿 [#54](https://github.com/Zheng-Chong/RoboRSR/pull/54)（线缆代理复位、柔性验收绑定模型版本）合进最新 `main` 后 CI 通过，仍是草稿，等作者转 ready；合并时按 #53 的改名把失败项写成 `reset_state`，`articulation` 走资产默认参数但不进 FEM 分支（见 PR 评论）。验证：每个 PR 合并后本机 `bash scripts/check.sh`（uv 临时环境）和 GitHub CI 都通过；没跑 GPU，也**没有 `r2s deploy`**：#48 的 `index.html`、#53 的平台验收项改名 / 柔性 prompt 版本（只让柔性旧确认失效）要部署后才在线上生效。上一个会话 `chongzheng/objects-name-levels`（worktree `../RoboDojo-name-levels`，基于 `origin/main@8b2a527`）：物体指令名称改成「大类 + 3 个从简到详的名称」，平台 83 件完备物体都写好并装进共享库，平台物体卡片和详情显示大类和名称（「最近任务」第一节）。上一个会话 `chongzheng/scenes-overlay-fix`：修办公室和吧台的照片叠图，办公室桌子按照片重新拟合、已装库，吧台没修（「最近任务」第二节）。再上一个会话 `chongzheng/scenes-complete-steps`（[PR #56](https://github.com/Zheng-Chong/RoboRSR/pull/56)）：平台上 4 个「完备」场景的离线检查、灯光对色、照片叠图、Isaac 渲染验证、装共享库，并在平台标记（「最近任务」第三节）。更早的会话 `chongzheng/platform-dataset-admin`：数据集标签补色、数据集管理员可在平台上改数据集、权限按仿真平台 / 数据集分开，[PR #52](https://github.com/Zheng-Chong/RoboRSR/pull/52) 已合并（`5a8e312`），10-30 10:1x 已 `r2s deploy`。更早的会话 `chongzheng/platform-isolation`：数采平台和 `5090-2` 上的工作区隔离，PR #50 已合并，10-30 00:23 线上已切换。之前的会话（场景 3D 预览、场景审核、办公室布局、物体指令名称、BanzhiFlywheel 改版等）都已进 `main` 并部署，见「最近任务」。下行保留主线历史。
主线历史：G1-D 桌面版 / 移动版（[PR #17](https://github.com/Zheng-Chong/RoboRSR/pull/17)）已于 2026-10-21 合并进 `main`。深圳实验室场景（[PR #22](https://github.com/Zheng-Chong/RoboRSR/pull/22)）已于 2026-10-21 合并（`2975b4a`）并部署到数采平台。更早：流水线规范化（[PR #1](https://github.com/Zheng-Chong/RoboRSR/pull/1)）和学校场景接入（[PR #2](https://github.com/Zheng-Chong/RoboRSR/pull/2)）都已于 2026-10-20 合并，短分支已删除。
当前目标：
- **榜单冲分（2026-10-22 起，20 天）**：用本平台做多轮 Coding Agent 仿真数据 → 评测 → 对抗式（找失败、补难例和恢复数据）迭代，提高 OpenWAM、pi0.5 在上游 RoboDojo 榜单（54 个 dual X5 任务）上的成功率。用户确认：榜单允许用自生成数据训练；训练在 dsw-4（一轮 ≤ 1 天）。见「最近任务」第一节。
- 把 G1-D 的三条流水线规范化：Real2Sim 采集（物体、场景）、仿真数据生成，以及本仓库内的仿真评估。训练在仓库外。

本文件只记录当前状态。逐次实验的细节（相机拟合、抓取调参、倒豆参数扫描、各次服务器验证）见 `git show 4fb9290:HANDOFF.md`。数采平台的运维细节（端口、账号、隧道、重启方法）已移到本机 `.agent/ops.local.md`，不入库，因为仓库是公开的。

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

## 最近任务

### Sand3D 公开刚体导入器与全量导入（2026-11-08，`cursor/sand3d-public-assets-2c62` → `chongzheng/objects-sand3d-render`）

- **范围**：`scripts/objects/sand3d.py` 与 `test_sand3d.py`。`select` 读 parquet / jsonl 的清单列（不读 `program`、`render`）；`convert` 把无关节 USDA 打成自包含 `object.usdz`。关节件排除。许可只收 CC-BY-4.0 / CC0 / Apache-2.0，并保留逐件 `attribution`。
- **物理**：源文件没有碰撞、质量、惯量和摩擦。凸包超过 64 顶点时按方向收到 64；质量 = 凸包体积 × 250 kg/m³，夹在 0.005–0.5 kg，记为估计。摩擦不写，加载器用 0.6 / 1.5。
- **全量运行（`chongzheng/objects-sand3d-render`）**：`5090-6` 从 hf-mirror 下两库 parquet 和无关节行的 USDA（`/data/robodojo-runs/sand3d-20261108/`，含 venv）；`select --rows` 改成可收多个文件。两轮转换：第一轮尺寸 / 网格失败的 asset_id 去掉后重选，类别编号连续。1970 候选 → 1389 转换（580 尺寸不合、1 无多边形网格）。
- **落地 + 渲染**（`5090-1`，`/data/robodojo-runs/sand3d-20261108/`，`final/` 是转换结果，`validation.json` 汇总）：`check_object.py --white-background`，每批 24 件、`CUDA_VISIBLE_DEVICES` + `cuda:0`（`--device cuda:1` 会卡住）。大批次里连续出现空白渲染，按 4 件一批重渲 34 件，恢复 24 件。结果 967 通过、422 待复核：412 件 3 s 内没静止（水果、蛋、球、扁平工具、锅居多），10 件白色细小物体在白底上判不出前景。待复核的没有放宽门槛改判。
- **平台**（`5090-2`，`/data/robodojo-runs/sand3d-20261108/`）：用用户的写 key 建资产分组 `sand3d`「Sand3D」，`PUT` 登记 1389 件（`twin` false、`asset_origin` public_dataset、`runtime_ready` false、`source` 为 HF 链接、`asset_validation` 和中文备注写结果），渲染和 `check.json` 用 `r2s publish … real2sim/objects/Rigid` 发布；API 核对 1389 件都有渲染和检查。
- **名称**：`object_names.json` 新增 1389 条。830 件与 SimReady 同源，直接引用 `Rigid/simready_<base>/00000`；559 件按渲染联系表起名（同款多件用尺寸、上游编号或系列区分）。`object_names.py check` 4480 条通过，`apply` 写进 `5090-1` 上全部 1389 个 `description.json`。上游只有漫反射色、没有贴图，名称按渲染外观。
- **资产库提交**：967 件通过的复制到 `5090-2:/data/robodojo-runs/sand3d-20261108/submit/`（460 MB，路径清单 `paths.txt`），`asset_client.py submit` 上传，提交 `20261108-191828-ac429e`（2901 个文件新增、0 替换）；网关实测 100–180 KB/s，传了约 50 分钟。参数顺序：路径要紧跟 `submit`，写在 `--root` 后面 argparse 不认。已批准（release 13）并 `r2s sync-assets`；API 核对 967 件 `auto.in_library` 为 true。
- **未做**：422 件待复核没有提交（要用就逐件看 `check.json`，改质量 / 碰撞后重跑）；抓取、任务、真机一致性都没验；`runtime_ready` 仍为 false。用户的 key 曾贴在对话里，建议在页面轮换。
- **验证**：CPU `pytest scripts/objects/test_sand3d.py` 6 passed；`object_names.py check` 通过；GPU 如上；本机 `bash scripts/check.sh`：ruff、格式、diff 检查通过，pytest 257 passed，17 failed + 1 collection error 都是 `scripts/dexhands`、`scripts/inspire` 读不到本机没有的 `Assets/Robots/*/model_contract.json`（不在 git 里），与本改动无关，交给 CI。

### 倒豆子 Plus：OpenWAM 6k 评测、失败归因、下一轮 500 条配方（2026-11-08 – 11-09，`chongzheng/rsi-beans-plus-failures`）

- **评测**：`openwam-g1d-beans-plus` v1（plus1000-s6000）、v2（narrow1000-s6000）各 975 回合（325 布局 × 3），队列在 5090-12（`/scratch/bp-eval-20261108/run/queue_server.py`，420 个单元，23 个单元因布局开局总被判不稳定没跑满，那些回合不计分母），5090-1/2/4/5/12 的空卡一起跑，11-09 01:20 跑完。严格成功 Plus 294/961 = 31%、Narrow 175/961 = 18%；G0 61% / 67%，G1 40% / 10%，G2 26% / 0%，G3 3% / 0%。
- **平台**：18 条评测记录 `owam-bp-{plus,narrow}-<g0..g3|d-*>-20261108`（API 建、status done，`result.json` 已 `r2s publish` 到 `real2sim/evals/<id>/`）；回合视频只发布了头部相机（5090-2 `/data` 99%，发布后剩 30 GB），腕部相机留在各机 `<base>/bp-eval-20261108/run/repo/eval_result`。
- **归因**（报告 `docs/pour-beans-plus-failures-20261109.md`，脚本 `scripts/datagen/pour_beans_plus_failures.py`，输出 `5090-12:/scratch/bp-eval-20261108/rsi/final/`）：≤ L2 内失败最多的是少量洒豆、倒完又倒回去、源杯剩豆；倒回去几乎只在同款杯对上（Plus 16%，不同杯 3%，Narrow 0.2%），视频确认是做完松手后又拿起满杯倒回空杯；plus_1000 只有 69 条同款杯对，基准 45% 是孪生杯对。小目标杯（0.85–0.95）严格 20%。
- **配方**：`pour_beans_plus_layouts.py recipe --recipe <json>`（分层：档位组合 / 各维权重、场景、杯池、`same` 同款杯对、缩放范围、干扰物数量，`check_stratum` 拒绝任何评测内容；第 k 层写 seed `--seed + k`，`sets.json` 带 `target`）；`pour_beans_plus_recipe.py` 从归因 `summary.json` + 训练记录生成配方（探索 150 = 30%、同款杯对 100、小目标杯 110、难杯 80、原配比 60）。采集插件 `g1d_pour_beans_plus_v2`：通过后录到松手、收臂、两爪张开再 90 帧静止；`collect.py` / `run_batch.py` 加 `--plugin`。
- **GPU 探针**：每层 50 个候选用 v2 采（不录轨迹）+ 每层 2 个录轨迹，脚本专家在 325 个基准布局上各 1 次（原计划 3 次，2、3 次因 CPU 太慢取消）；结果在报告第四、五节：专家严格 366/417 = 88%（G0 80%、视觉诊断 63%，失败多是洒 1–3 颗，允许洒 ≤ 3 颗时 96%），Plus 的成败和专家在同一布局上的成败无关；探针各层合格率 39–56%，候选数按合格率下界定。Plus 的少量洒豆 102/136 只洒 1–3 颗，和专家一样，是严格判据的噪声底，报告建议下一轮评测加报「洒 ≤ 3 颗」宽容成功率（Plus 现 44%）。汇总的 sidecar 在本机 `/tmp/bprsi/rsi_out/` 和 `5090-12:/scratch/bp-eval-20261108/rsi_out.tgz`。运行目录各机 `<base>/bp-eval-20261108/rsi/`（`runner.sh` + `jobs/`，覆盖 Assets 含 recipe 文件夹 1300–1304；探针用的是按 11-08 22:00 部分数据生成的配方，难杯池和最终版差 5 只）。
- **踩坑**：评测机的 XPolicyLab 只有 `client_server`，`collect.py` 录制要 `XPolicyLab.utils`；缺了它 `collect.py` 照样退出 0（`Success nums: 0`），`runner.sh` 改为日志里有 `unhandled exception` 就判失败。5090-2 上 `scp` 会断（`Connection closed`），`ssh … cat >` 可以。其他人的 `fill_keep.py` / `hold.py` 会抢刚空出来的卡。
- **验证**：本机 `bash scripts/check.sh`（`.venv`，按 CI 装了四只手的临时 `Assets`）282 passed、4 skipped；GPU 上 v2 轨迹最后 90 帧静止、两爪张开。
- **未做 / 下一步**：按配方采 500 条（命令见报告第五节），和 6k / 20k 恒定学习率（DLC `dlc1hatdl7u9d6fq`、`dlc1k2pbez1184uq`，11-09 上午出）的结果比；评测原始数据在 `/dev/shm` 的两台（5090-4/5）重启即失，需要的话先打包；`5090-2:/root/.r2s_beansplus.key` 对应的写 key 用完应撤销。

### 倒豆子 Plus 窄泛化对照组 `g1d_pour_beans_plus_narrow_1000`（2026-11-06，`chongzheng/datagen-beans-plus-narrow`）

- **目的**：给 `g1d_pour_beans_plus_1000`（五维 L0–L2、两场景、54 只训练杯）做对照，模仿真机数采只泛化两样：两只杯子的位置（空间 L2 可达范围，源杯左右各半）和桌上 2–4 个训练干扰物；基座、升降、桌高、灯光、材质按场景原样，孪生杯对 `plastic_cup/00000`、红豆 462 颗、相机不扰动、2 句标准指令。只在深圳实验室 `g1d_shenzhen_lab_beans_rigid_collect`，验收 `plus_v1`。
- **代码**：`pour_beans_plus_layouts.py narrow --scene <场景>`（`NARROW` 档位 + `NARROW_FIXED` 固定基座 / 灯光 / 材质），`test_datagen.py` 覆盖；合并 main 时和 #183 的 `--reps` 合在一起。采集用 `f4d3c1e8`（plus_1000 是 `6733fe1`；中间 main 加了 G1-D 黑色外观件 #177，只影响画面）。
- **采集**：11-06 在 5090-1…6、5090-10…15 共 12 台机器，运行目录 `/data/robodojo-runs/beans-narrow-20261106/`（批次 `narrow_a`…`narrow_u`，`narrow_l/n/p` 没出数据），候选 seed 1401–1409、1690–1699、2000–2001（各 1500），分片 1410–2069。合格回合一落盘就写进华为 OBS `obs:yw-2030-extern/Employee/chongzheng/raw/beans-narrow-20261106/`（5090 上挂载在 `/obs/Employee/chongzheng/`；OBS 不能删，只写终版文件）。3679 次尝试、1140 合格（31.0%）；目标 1030 后 goal 脚本 STOP。
- **导出和审计**（5090-3，从 OBS 读原始数据）：按批次 / seed / 布局顺序取前 1000 个不同布局（`narrow_a`…`narrow_r`，布局 seed 1410–1941 共 87 个），1000 回合 / 664785 帧，25.5 GB；`audit.py` 1000/1000 重新判定合格、布局不重复。数据集目录也写进 OBS `datasets/g1d_pour_beans_plus_narrow_1000/`（`rclone check --download` 140 个文件 0 差异）。
- **发布**：OSS `/mnt/data/chongzheng/openwam_g1/data/g1d_pour_beans_plus_narrow_1000.tar`（sha256 见 `registry.json`，写时算、回读一致）；ModelScope 私有 `ChongZheng/g1d_pour_beans_plus_narrow_1000`；数据质检 1000 回合（`qc_publish.py` 在 `5090-2` 的 `/dev/shm` 编码后 `r2s publish … eval_result`，API 核对 1000 条、轮次 r2）；轮次记录 `real2sim/collections/g1d_pour_beans_plus-r2/`（`round.json`、`result.json`，已 `r2s publish`）。轮次用 `-r2` 而不是单独的名字：页面按目录名去掉 `-r<n>` 认任务。
- **平台访问**：11-06 16:54 起网关 10081 只放行 WireGuard，5090-2 和本机直连都不通；API 改在 `Aliyun` 上调 `127.0.0.1:10081`（key 从 `5090-2:/root/.r2s_beansplus.key` 经管道读，写进远端 600 临时头文件，用完删）。
- **训练**：DLC `dlc18mv2mjdjlovc`（从 `dsw-1` 用 `g1d_train_dlc.py submit --no-wait`；job.json 除名称外和 plus_1000 的 `dlcvwcutnj0vpk7o` 完全相同：4 × 8 卡、每卡 batch 8、全局 256、6000 步、每 1000 步存、优先级 9、同一初始权重和镜像），作业目录 `/mnt/data/chongzheng/openwam_g1/dlc/g1d_pour_beans_plus_narrow_1000-20261107T010640/`。
- **上线**：[PR #192](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/192) squash 合并 `1254cb3`，11-07 01:12 `r2s deploy 1254cb3`（之前线上是 main 上的 `7465c7f`），`/api/info` 的采集数据有 `g1d_pour_beans_plus_narrow_1000`（1000 条）；平台数据集草稿 `beans_plus_narrow@v1`（parts 只有这一份，经 API 建）。
- **清理**：12 台 5090 的运行目录（含 `/scratch/jobs/…`、`/dev/shm/…` 的目标和 GPUS 记录）、`5090-3:/dev/shm/beans-narrow`、`5090-2:/dev/shm/beans-narrow-qc` 已删；删之前每台的布局（候选和分片 1401–2069）、批次 status / 配置、全部回合 sidecar json（含未通过的）、日志和脚本各打一个 tar 写进 OBS `raw/beans-narrow-20261106-meta/<主机>.tar`（sha256 写前算、回读一致；5090-5 到 OBS 上行只有约 70 KB/s，经 5090-4 写）。`dsw-1:/root/beans-narrow/lerobot/` 留着解包副本（24 GB，根分区 86%），正本以 OSS tar 为准，不需要可删。5090-1 上已冻结基准的残留 worker（`beans-plus-bench-20261105`，pid 2237735）已停，那个运行目录没动。
- **传输经验**：5090 → dsw-1 公网链路同一时刻有时 27 MB/s、有时单连接 60 KB/s；`narrow_tar.sh` 每轮等所有流结束才重试，最后几个大文件会卡住，补救是按 8 MiB 段 `ssh … dd skip=` 并行拉、拼接后按 `sha256.json` 核对（几分钟拉完 200 MB）。
- **未做**：开环回放抽查；`5090-2:/root/.r2s_beansplus.key` 对应的写 key 用完应撤销。

### 办公室 `real_scene1_office` 第三版：两层 L 形办公桌、木纹、库里的篮子、西墙西移（2026-11-06 晚，`chongzheng/scenes-office-desk-wood`）

- **用户反馈**：办公桌要贴图更逼真；桌上的篮子在资产库（`Rigid/basket/00000`）；p0 叠图近端桌沿和篮子明显有误差；门其实离沙发很远（用户选「西墙往西移，房间更大」）；L 形两边不同高，靠窗那段更低、下面有柜子。
- **改动**（只改 `build_scene.py` 的背景和 `check_scene.py`）：`desk_east.x0` 0.59 → 0.575（p0 叠图）；`desk_return` 改成矮侧柜（台面 0.60，靠办公桌一端到 y −1.49 是放活动柜的空位，其余是木柜和踢脚，碰撞体 0–0.60），活动柜高 0.575、抽屉重新分；`desk_wood` 材质换掉 `desk_orange`，程序生成的木纹贴图 `usd/textures/desk_wood.png`（均值仍是原来的照片色，`wood_uv` 让纹理顺着长边）；篮子 `add_library_prop` 引用 `usd/objects/lib/Rigid/basket/00000`（拷入库副本，刚体关掉当背景），窗端小绿植放到侧柜上；`room.x0` −2.65 → −3.05，门边椅 x −2.15 → −2.55，电视、`DeskWest` 不动。`check_scene.py`：资产库物体的渲染网格（`objects/lib/` 下、没有 `CollisionAPI`）有退化三角形只记进 `library_render_degenerate`，不再算失败（篮子网格有 2 个）。
- **西墙依据**：四个候选 x0 投到 p0、v0100、v0160、v0040：v0160 门框对 −2.65，v0100 对 −3.0…−3.3，p0 在 −3.6 以外，都是离相机最远的部位、SfM 相机误差大，取 −3.05；p0 里白色门框改后对上。
- **验证**：本机 `check_scene.py` 31/31，椅子 FCL 无相交；`scene_parts.py`、`export_glb.py`、`make_demo.py`、`make_manifest.py`；p0 / v0100 叠图核对；`5090-2:/data/robodojo-runs/office-photo-20261106/`（GPU 7，GPU 6 被别人占用）RTX 照片对色 L\* 38.0 / 照片 33.3、b\* 2.0 / 4.0（|ΔL\*| 4.7、|Δb\*| 2.0），封面重渲；`g1d_general_pickup` seed 0 `success_rate` 1.0、`eval_time` 1。
- **平台和资产库**：`r2s publish` 了 `preview/`、`usd/`、`scene_spec.json`、`check_report.json`、`manifest.json`、`PLAN.md`、`ISAAC_INTEGRATION.md`、`build_scene.py`。资产库新版 **`20261106-215349-04078f`**（9 新增、9 替换、6 不变，说明写了取代 `20261106-163913-797820`）待审核：**批这一版，`…-163913-797820` 驳回**；批准后 `ssh 5090-2 r2s sync-assets`。11-06 16:54 起网关主机的 `aliyun-vpn-fw`（iptables `ALIYUN_VPN_WEB`）让 10081 只放行 WireGuard，`5090-2` 和本机直连被 reset；这次按用户要求走 SSH 转发提交：本机 `ssh -f -N -L 18081:127.0.0.1:10081 Aliyun`，再 `ssh -R 18081:127.0.0.1:18081 5090-2` 里用 `R2S_URL=http://127.0.0.1:18081` 跑 `asset_client.py submit`（`r2s sync-assets` 若也走 10081 会被同样挡住，到时同样处理）。
- **宣传片**：`scene/scene_data.js`、`office_ov_p0`、`office_render_p0` 换新，对色数字 4.7 / 2.0，`export/scene.mp4` 重导（66 s）。

### 办公室 `real_scene1_office` 第二版：办公桌顶到东窗、L 形侧桌、小边几，椅子不再穿模（2026-11-06 傍晚，`chongzheng/scenes-office-desk-window`）

- **用户反馈**：任务桌挨着的办公桌还是没靠窗；门边角落的椅子穿模；补拍了窗端（办公桌窄端顶着窗下墙板，靠窗一段侧桌，下面白色抽屉柜，桌上兰花、纸巾盒、小绿植，窗台一本书）和电视墙下（玻璃柜旁一张方形小边几，橙色木面、铝合金细腿，上面一盆凤梨）两张照片。
- **原因**：上一版 `desk_east` 用的是 10-24 三角化的 x 0.59–2.15（「+X 端离东窗 0.85 m」），东墙在 x 3.00 是对的；那 0.85 m 是桌子少建了一截。门边椅 (−2.15, 1.64) 椅背插进北墙 11 cm；墙角皮椅插进东北角墙垛（FCL 网格相交，`check_scene.py` 不查椅子）。
- **改动**（只改 `build_scene.py` 的背景）：`desk_east.x1` 2.15 → 2.99；新增 `desk_return`（x 2.03–2.99、y −1.87–−0.55，前沿和活动柜面齐，带碰撞体）；`pedestal` 高 0.60 → 0.735，去掉自带台面，抽屉 0.03/0.33/0.58；`bench` 换成 `side_table`（x −0.30–0.28、深 0.55、高 0.44，`add_side_table`，凤梨）；`add_desk_props`（兰花、纸巾盒、小绿植、窗台书，只有可见网格）；门边椅 y 1.64 → 1.51，墙角皮椅 y 0.84 → 0.80。任务桌、桌面物体、机器人站位不变；小边几前沿 y −1.56，离机器人底盘中心（y −0.73…−0.93）够远。
- **叠图说明**：v0300/v0340 里窗端桌面投影比照片高 20–30 px，但把桌端从 x 2.70 挪到 3.00 投影只差几个像素，窗台线同样偏高，是 SfM 相机在远处的误差，不是桌子长度，所以按照片和用户说法顶到墙。
- **验证**：本机 `check_scene.py` 31/31，椅子与背景网格 FCL 无相交；`scene_parts.py`（`parts.json` 不变）、`export_glb.py`、`make_demo.py`、`make_manifest.py`；`5090-2:/data/robodojo-runs/office-photo-20261106/`（GPU 6）RTX 封面和照片对色重渲（第一次 `get_rgba` 空数组，重跑正常）：L\* 37.8 / 照片 33.3、b\* 2.0 / 4.0（|ΔL\*| 4.5、|Δb\*| 2.0，按整幅中位数重算；上一版原始值 4.2）；`g1d_general_pickup` seed 0 `success_rate` 1.0、`eval_time` 1。
- **平台和资产库**：`r2s publish` 了 `preview/`、`usd/`、`scene_spec.json`、`check_report.json`、`manifest.json`、`PLAN.md`、`ISAAC_INTEGRATION.md`、`build_scene.py`。资产库新提交 `20261106-163913-797820`（6 新增、9 替换），说明里写了取代 `20261106-152222-a3fcfc`：**审核时批这一版，上一版驳回**；批准后 `ssh 5090-2 r2s sync-assets`。
- **宣传片**：`scene/scene_data.js`、`office_ov_p0`、`office_render_p0` 换新，对色数字 4.5 / 2.0，`export/scene.mp4` 重导。


- **用户要求**：办公桌其实靠窗，重建的场景没有；桌面物体不够细；场景和照片要更对齐、更逼真（宣传片第一节用）。用户定的口径：直接改正式孪生 `real_scene1`（撤销 10-29 的房间平移），之后走资产库审核；桌面物体先用资产库已有的高精度孪生，没有的再在 `build_scene.py` 里细化。
- **房间**：`build_scene.py` 去掉 `ROOM_SHIFT`，房间坐标就是照片 / SfM 坐标（`fit_table.py` 拟合的任务桌位姿 (−4 mm, −9 mm, −0.53°)，和原点差 1 cm 内）。办公桌、窗户、沙发、盆栽都回到照片位置；`reference/cameras_scene.json` 不再需要先平移。
- **桌面物体**：两只蓝杯引用 `Rigid/plastic_cup/00001`（24 g），黑纸杯引用 `Clutter/paper_cup/00000`（22 g），拷进 `usd/objects/lib/<asset>/`（`object.usdz` + `metadata.json`，`.gitattributes` 加了 `real2sim/**/*.usdz` 走 LFS）；库物体根节点自带 xformOp，`scene.usda` 先 `ClearXformOpOrder()`。重建用 `--assets <Assets 根>` 取库文件，找不到时用 `usd/objects/lib/` 里的副本。纸巾包改成圆角盒 + 抽口 + 两张纸、按照片重画印花贴图 `tissue_print.png`；毛绒玩具改成多部件（身体、脸、钥匙圈，绒毛贴图 `plush_fur.png`，凸包碰撞）。去掉旧的手搓杯子材质和 `cup_profile` / `cup_wall_colliders`。
- **工具修正**：`check_scene.py` 不把 Kit MDL（OmniPBR / OmniSurface / OmniGlass）算未解析，多边形按扇形三角化，纸杯底部判定按高度 15%；`scripts/scenes/render_scenes.py --photos` 的照片相机把裁剪范围设成 (0.01, 1000)（USD 默认近裁剪 1 m，近处桌面被裁掉，之前办公室照片对色图因此不对）；`make_demo.py` 按面角点三角化（法线、UV 跟着索引）。
- **验证**：本机 `check_scene.py` 31/31；投影叠图 dx = 0，留出视角桌沿 4.3 px（< 5 px）；`5090-2:/data/robodojo-runs/office-photo-20261106/`（GPU 6）RTX 照片对色 p0–p4：|ΔL\*| 4.3、|Δb\*| 2.0（之前 4.2 / 3.0），办公桌靠窗、沙发、盆栽、5 个桌面物体都和照片对上；`g1d_general_pickup` seed 0 `success_rate` 1.0、`eval_time` 1。本机 `ruff`、`git diff --check`、`pytest scripts/scenes`（17 passed）、`task_inventory.py --check` 通过；本机没 pytest venv，完整 `scripts/check.sh` 由 CI 跑。
- **平台**：`r2s publish` 了 `preview/`（新 RTX 对比图、`scene.glb`）、`usd/`、`scene_spec.json`、`check_report.json`、`manifest.json`、`PLAN.md`、`ISAAC_INTEGRATION.md` 和几个脚本。**资产库**：`Room/real_scene1` 新版提交 `20261106-152222-a3fcfc`（账号 chongzheng，key `/root/.r2s_beansplus.key`）待仿真平台管理员在「资产 · 资产入库」审核；批准后 `ssh 5090-2 r2s sync-assets`（10 分钟定时也会同步）。和共享库现版比：新增 6 个文件、改 9 个、无删除。
- **风险**：共享库同步后，`g1d` 系列任务看到的房间相对 10-29 版整体沿 +x 移 0.84 m（任务桌在房间里回到西边，任务桌、布局、机器人站位不变）；已发布的办公室数据是在平移后的房间里采的，背景不同。要复现旧画面，用资产库上一版或 `backup-shared-room1-20261029-160726.tgz`。
- **宣传片**：`BanzhiFlywheel-video/scene/` 换了 `scene_data.js`、叠图、RTX 对比图和头部相机图（旧的在 `scene/assets/_old_20261105/`），对色数字改成 4.3 / 2.0，`export/scene.mp4` 已重导（66 s）。

### 倒豆子 Plus 分级泛化测试基准（2026-11-05 下午 – 11-06 下午，`chongzheng/bench-pour-beans-plus`，[PR #183](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/183)）

- **用户要求**：按 README §三 建基准：G0（25，全 L0，办公室）、G1 / G2（各 50，办公室 / 深圳）、G3（50，全 L3，留出场景 `g1d_lab`、评测杯和超范围缩放、超范围相机 / 成像、留出指令模板）、单维诊断（每维每档 L1–L3 各 10，其余 L0），共 325；只留脚本专家在 `plus_v1` 下做成、复位稳定的布局；按候选顺序取前 N 个合格，不按先跑完先入选。中途走过自加的 `heldout` 模式，被用户纠正后删掉、结果没复用。
- **结果**：325 个布局冻结在 seed 1320–1328（G0–G3 = 1320–1323，诊断 spatial / visual / object / camera / language = 1324–1328，每组每个场景一个目录，目录里有 `benchmark.json`），清单 `real2sim/tasks/g1d_pour_beans_plus/benchmark.json`（每个布局的候选、全局序号、档位、杯子、缩放、指令、sha256，和每组的过滤统计）。专家通过率（合格 / 用掉的候选）：G0 25/68（37%）、G1 50/116（43%）、G2 50/117（43%）、G3 50/198（25%）；诊断 spatial 30/105、visual 30/74、object 30/48、camera 30/64、language 30/93；合计 325/883（37%）。G3 以外 410 个淘汰里 276 个是任务判成功但没过 `plus_v1`、119 个专家没做成、15 个复位不稳；G3 的 148 个淘汰：110 个专家没做成、36 个没过 `plus_v1`、2 个复位不稳——G3 因此是「分布外但专家可解」，比未过滤的 L3 容易，平台说明写了。
- **平台**：9 个测试基准 `pour_beans_plus_g0…g3@v1`、`pour_beans_plus_d_{spatial,scene,object,camera,language}@v1`（active，每布局重复 3 次、专家对照，孪生检查全否；合计 975 回合），11-06 用 chongzheng 的 API key 建、读回核对。布局提交资产库 `20261106-143704-f50ca4`（17 个目录、6.1 MB，**待管理员在「资产 · 资产入库」审核**，之后 `ssh 5090-2 r2s sync-assets`；上传时网关回 502，但提交已登记）。审核同步前平台评测找不到这些布局。
- **评测命令**：`bash scripts/robodojo.sh eval --policy-dir <policy> --task g1d_pour_beans_plus --ckpt <ckpt> --policy-env <env> --env-cfg <g1d_beans_rigid_collect | g1d_shenzhen_lab_beans_rigid_collect | g1d_lab_beans_rigid_collect> --seed <1320–1328> --action-type joint --eval-num <布局数 × 3>`；三种 env 配置的 `--dry-run` 都通过。
- **代码**：`pour_beans_plus_layouts.py bench --reps N`（N 遍 325，第一遍即设计的 325，之后同分布备用）；`scripts/datagen/pour_beans_plus_bench.py`：`round`（`--rep/--reps` 选遍数，`--factor` 每组只取 factor × 缺口 / 已有通过率个，`--skip` 跳过在跑的目录，跳过已有结果的候选）、`status`、`freeze`；`collect.py` / `run_batch.py --no-trajectory` 只写质检单。候选 `bench --reps 12 --seed 1341`（前 6 遍与最初的 1340 逐字节相同）。
- **运行**：运行目录 `/data/robodojo-runs/beans-plus-bench-20261105/` 在 `5090-6`（汇总、冻结；`pull.sh` 经内网拉别的机器的结果）、`5090-1`、`5090-5`；代码 `2568916` 的 collect / run_batch。11-06 10:10 起按约定用 `5090-5` GPU 1–7（每卡已有 1 个 `datagen_icl`，所以我开 3 路，共 21 路），13:35 全满后停掉、写 `5090-5:…/DONE_5090_5` 还卡。11-06 09:24 我在 `5090-5` 的 28 路被同时杀掉（日志 7 秒内全停、无报错、无 OOM），时间上紧挨对照组 09:25 起批次，最可能是按进程名的清理；之后停进程一律按 `/proc/<pid>/cwd` 只杀自己运行目录的。`5090-5` `/data` 只剩约 3 GB：环境自己写的回合视频（每回合约 6 MB）和 Kit 纹理缓存会涨，`clean_videos.sh` 边跑边删视频。
- **验证**：本机 `bash scripts/check.sh origin/main` 278 passed、5 skipped、82 subtests passed；`test_datagen.py` 布局用例；冻结时逐个比对布局 sha256 与质检单；平台读回 9 个基准的条目、布局数、档位。没在仿真里用策略实跑这些 seed。
- **剩余**：资产库审核 + `r2s sync-assets`；G1 / G2 跨办公室和深圳两个条目，平台按条目各跑一次。`real2sim/grippers/aurora_lite/reference/aurora_lite_gripper.step` 在工作树里显示修改只是 LFS 状态，别提交。

### G1-D 黑色塑料件（底盘、激光雷达、肘部）、封面不再陷进地板；四只灵巧手进本体管理（2026-11-04 晚 – 11-05，`chongzheng/robot-g1d-chassis-trim`）

- **本体管理**（无代码改动）：生产仿真后端从 `df917d1` 快进部署到 `231eb87`（`r2s deploy`，网页子模块 `660d12e` 推成 `refs/web/660d12e…`；这次一起上线了中间约 60 个已合并提交）。四只手的模型文件（LFS 实体）经 `r2s publish …/robot real2sim/robot` 发布到状态目录；名称经签名 API 写进登记（owner `liuzhonghan`）；封面是 Isaac 渲染的 `preview/sim.png`，经 `r2s publish` 发布。4.8 GB 验证压缩包没解到平台。
- **起因**：用户拿实机照片对比，觉得底盘不对。官方旗舰版底盘 557 × 525 × 215 mm（不含激光雷达），`AGV_link` 网格 538 × 524、地面到顶面 197 mm：长短 19 mm、高矮 18 mm，宽度一致；照片是官方渲染图，不能量尺寸。差别主要在外观：官方网格是一整块银色外壳，实机正面有黑色传感器面板、底部有一圈黑色围边，网格里也没有万向轮和激光雷达。
- **改动**：`env/robot_manager/robot_config/_g1d_trim.py`（只依赖 numpy；11-05 由 `_g1d_chassis.py` 改名）生成只用于显示的黑色件网格（不加碰撞），`g1d.add_black_trim(prim)`（原 `add_chassis_trim`）在生成模型时把它们加到 `AGV_link` 下，Dex1 版、移动版、Aurora 版、Inspire 版和另外三只灵巧手的 spawn 函数都在绑完连杆材质后调用。不改任何网格或共享资产。
- **前面板**（11-05 晚按用户反馈重做：原来裁外壳三角形得到的平板只在前脸上，实机是往上包住顶面一部分、上面有传感器窗口）：`PANEL` 是一条折边薄板的截面，沿前脸弧度（射线量得 y = 0 处 x 0.2725、y ±0.16 处 0.2566，与高度无关）扫掠：前脸 z −0.036…0.08，离外壳 1.5 mm，绕顶边 6.5 mm 圆角，再伸进顶面 2 cm（z 0.0865）；宽 ±0.16 m。`WINDOWS` 是左右对称的四个圆角窗口：上面一对 31 × 19 mm（y ±0.1025、z 0.052），下面一对 94 × 25.5 mm 的长圆槽（y ±0.095、z 0.0085），离面板 1.5 mm。窗口位置和尺寸按宣传图目测。材质：面板用亮面黑 `GLOSS_BLACK`（和雷达共用，粗糙度 0.12，哑光黑正对主光时渲染成灰色），窗口用哑光黑。网格 `AGV_link/front_panel`、`AGV_link/panel_windows`；原 `chassis_trim`、`trim_polygons` 删掉。
- **11-05 追加**（用户拿官方宣传图对照）：
  - 激光雷达：`AGV_link/lidar`，立柱和前沿之间、中轴线上的亮面黑色圆台，中心 x = 0.17（用户给的左前方宣传图里约在立柱到前沿 2/3 处；原来放在 0.135 紧贴立柱，用户指出不对）；按宣传图做成旋转体（`LIDAR` 的轮廓：直径 10.8 cm 的底座环、约 9.5 cm 略鼓的主体、圆角顶边，高 4.1 cm），带平滑法线，亮面材质 `GLOSS_BLACK`（粗糙度 0.12）；尺寸目测、未实测；只用于显示，不加碰撞（`UsdGeom.Cylinder` 在 RTX 里只有 12 个侧面，所以用网格）。头部相机看桌面时被躯干挡住，对操作任务基本没影响，主要影响封面和第三人称叠图。
  - 底部防撞条：`AGV_link/bumper`，沿外壳在该高度的轮廓（射线量得 x −0.264…0.267、y ±0.246、圆角约 0.1 m，拟合成圆角矩形）扫掠出的黑色橡胶环，凸出外壳 12 mm、z −0.083…−0.057、外边倒圆角，内沿伸进外壳 12 mm 盖住拟合误差。凸出量按官方长度定：557 mm = 外壳 538 mm + 两端各约 10 mm，宽度 516 mm 不超过官方 525 mm（轮拱处）。和雷达共用 `_sweep`（轮廓扫掠，平滑法线）。
  - 手臂黑色件统一成 `BLACK_FACES`（按连杆坐标系的面中心选面）：原来的前臂黑环（`elbow_link` x 7.5–20 cm），新增肘关节端盖（`shoulder_yaw_link` 朝躯干一侧、肘轴周围半径 3.2 cm 的凸台，|y| > 2.85 cm，左右各约 1850 个面）。`_paint_faces` 先取 visuals 上已绑的材质、解除这一层的强绑定，再逐网格绑原材质加黑色子集。原 `_paint_ring` 只有 Dex1 版和 Aurora 版调用，四只灵巧手版本没有黑环，Aurora 的黑环被 visuals 上的强绑定盖住；现在所有版本都经 `add_black_trim` 画。
  - 镜像副本没同步：`real2sim/scenes/real_scene3_lab/build_scene.py`（上海实验室墙角那台静态 G1-D，用的是 `g1d_v4` URDF，场景要重新烘焙）只有前臂黑环，没有底盘饰面、雷达和端盖；`scripts/g1d/calib_toolkit/`、`scripts/g1d/dex1_camera/runtime/` 是同事工具包的原样快照，也没改。
- **封面陷进地板**：`scripts/embodiments/render_embodiments.py` 只把落地高度写进 `init_state`，固定底座在 `sim.reset()` 后不会套用，机器人停在 z = 0，底盘下半截和轮子埋在地板里（之前所有 G1-D 封面都是这样，底盘看起来像薄板）。现在 reset 后写回根位置。任务环境用 `default_root_pos`，不受影响。
- **验证**：`scripts/g1d/test_g1d_body.py` 新增一项，拿真实 `AGV_link.STL` 检查面板只在外前脸、宽 ±0.16 m、面板和围边之间留出银色窄边、围边绕满四周（LFS 指针时跳过），本机 5 passed；改动文件 ruff 和格式检查通过。`5090-2` GPU 3 在隔离目录 `/data/robodojo-runs/embodiment-render-chassis-trim-20261104/` 渲染了 `g1d`、`g1d_mobile` 和四只灵巧手：面板、银边、围边都显示正常，底盘离地。没跑任务环境。
- **封面**：`g1d` 和四只灵巧手的新封面已经 `r2s publish …/out real2sim/embodiments` 发布（旧图在 `state/backups/publish-*`）。`g1d_mobile` 没重渲：共享库 `Robots/g1d/` 里没有 `g1d_mobile_dex1.urdf`（要先 `build_asset.py`），平台上还是旧的陷地封面。
- **11-05 验证**：`test_g1d_body.py` 新增端盖 / 黑环选面（真实 STL：只选朝躯干一侧的凸台）和雷达网格（坐在顶面、在立柱前方、左右对称）两项，防撞条一项（长度 557 ± 5 mm、宽不超过 525 mm、凸出外壳、在面板下方）；本机 `bash scripts/check.sh`（uv 临时环境，灵巧手测试资产装在临时目录）259 passed、4 skipped、82 subtests passed。`5090-2` GPU 6 隔离目录 `/data/robodojo-runs/embodiment-render-black-trim-20261105/`：`g1d` 和四只灵巧手的封面，外加手臂下垂的整机 / 肘部 / 雷达特写（`closeup.py`，运行目录里的临时脚本，没入库），端盖、黑环（灵巧手版本也有）、雷达都显示正常。
- **11-05 晚前面板验证**：`test_g1d_body.py` 用新的面板项（真实 STL：贴着前脸弧度、伸到顶面、窗口在面板前方且在面板范围内）替换了原来的裁剪面板项；本机 `check.sh` 260 passed、4 skipped。`5090-2` GPU 3 同一隔离目录重渲封面和特写：封面上面板是黑色、能看到包住顶边和四个窗口；特写在白色环境光下黑色件（面板、防撞条）都偏灰，是灯光，不是法线（已核对绕向和法线一致）。封面已重新发布。
- **对照官方参数表（11-05，没改代码）**：升降行程 420 mm、腰部 Z ±155° / Y −2.5°~+135°、宽 525 mm、底盘 1.5 m/s 都和 URDF / 配置一致。不一致的：① 地面到头顶仿真 1321 / 1741 mm（立柱最低 / 最高），官方约 1260 / 1680，固定多 61 mm，而底盘反而矮 18 mm，差在立柱以上，要实测（地面到底盘顶、到肩关节、到头顶）；② `g1d.py` 的 `arm` 执行器 `effort_limit_sim=100`，URDF 是肩肘 25、腕 5 N·m（官方单臂负载约 3 kg），**用户已要求改回 URDF 值，下一步单独开分支**，要 GPU 回放验证并在 CONTRACT 记一笔；③ 立柱速度配置 76.5 mm/s（SDK），官方表约 60 mm/s，待用录像实测；④ 整机重量官方约 90 kg、URDF 约 70 kg，固定底座、关重力，不影响。
- **待办**：PR 合并后才进 `main`；要让平台上的仿真用上，需要 `r2s deploy`。万向轮、后脸没有建模（没有后视照片）。雷达尺寸待实测。

### 具身数据清单跟上 /mnt/data/datasets（2026-11-04 下午，`chongzheng/platform-ds-catalog-live`）

- **起因**：用户问清单是不是实时的。不是：盘点文件停在 11-01 18:11（内容日期 10-31，281 条 / 99 组）；巡检每轮 `inventory_replaced=false`，因为 `_incoming/` 是空的；页面只在加载时读一次清单，标题旁还挂着「仅作示意，未支撑实际业务」。巡检报告里 67 个「未登记」大多是盘点里已有的老数据集（盘点不记本地路径，巡检拿目录名猜组名猜不中），RoboFAC、lingbot 两个扫描 10-31 起没进程（`dsw-1` 那时重启过）。用户四项都要。
- **老目录补登记**（用户确认了对照表）：`dsw-1` `/mnt/data/datasets/_stats/_incoming/` 写了 192 个登记文件（`by: backfill-20261104`）：120 个 `existing`（103 个名字一致；17 个名字有出入，用户确认：RoboMIND→RoboMIND (v1.0)、OXE→Open X-Embodimen、robo_net_raw→RoboNet、LIBERO 拆 4 个、RC1.0 / RC1.0_raw→RoboChallenge1.0、Robochallengev2_* 两个→RoboChallenge2.0 等；`Unitree_G1_Dex1`、`Unitree_G1_WBT`、`OpenAoE` 整个目录对一组），10 个 `ignored`（`*_features_G`、`*_sidecar*`、`wam_libero_droid_text_G_256`、`*_afford` 三个、`EWAM-Tac/OPENTOUCH.broken`），60 个新数据集 `ready`（EWAM-Tac 下 36 个子集是一组 `ewam-tac` 的各版本，其余 24 个各一组；`source` 按目录名猜，触觉和 `g1d_*` 两个写 `unknown`，待管理员确认），`EgoVerse`、`xperience-10m` 还在下载记 `downloading`。机构目录不登记。生成脚本没入库（只用了一次，对照逻辑写在本节）。
- **`ds_apply.py`**：可选第 4 个参数 `INCOMING_DIR`：给盘点里没有的 `ready`、非 `existing` 登记建组和版本（`group_id` 缺省用 `id`、id 被占就跳过；版本 id `incoming-<id>`；数值空、`state`「已下载」；不在 HF / ModelScope 的链接写进备注，因为页面校验只收这两家）；摘要名 `组名@版本名` 写进那个版本。新测试 `scripts/datasets/test_ds_apply.py`，接进 `check.sh`。`dsw-1` 的 `/root/ds_apply.py` 已换成这版（旧的 `ds_apply.py.bak-20261104`）。
- **协议 v1.2**（`PATROL.md`）：目录按登记文件的 `path` 对应，不再猜；`existing` 记 `scanned`、不自动重扫（要重扫加 `rescan: true`）；`ignored` 不列出；`version` / `group_id` 与 `组名@版本名` 扫描名；建组交给 `ds_apply.py` 第 4 个参数，不手改盘点；停掉的扫描（没完成又没进程）重新排队，优先于新数据集，一天最多 2 次。**要用户把 v1.2 发给巡检 agent。**
- **14:55 盘点替换**（持巡检锁）：先跑 `ds_report.py` 全量重汇总，再 `ds_apply.py … _incoming`：281 条 / 99 组 → 341 条 / 124 组，日期 2026-11-04；已有版本只有 RoboFAC-dataset 的数字变了：它其实早就 1370/1370 扫完，旧 `summary.json` 是重启前的 949，重汇总后计入 14485 条、64.40 h。`test_dataset_catalog.cjs` 通过。备份 `dataset_inventory.json.bak-20261104-145510`（同目录 `/mnt/workspace/r2s-data/state/`）。
- **续扫**：`_stats/_logs/resume_20261104.sh`（日志同名 `.log`，5 个读进程，旁边有一路 EgoVerse rsync 往 OSS 写），14:41 起：lingbot-GM-100 剩 8 个包（292/300），然后 RoboFAC（全部跳过）。两遍。
- **页面**（`BanzhiFlywheelWeb` `ef2697c`）：状态接口的 `inventory` 加 `updated`（文件 mtime）；数据集页每 30 秒刷新状态时发现盘点文件变了就重读清单并重绘（有数据集编辑表单开着时只重读、不重绘）；标题下写「盘点文件 <时间>，巡检替换后页面自动更新」；去掉「仅作示意，未支撑实际业务」标记和说明里的同一句。
- **验证**：本仓 `bash scripts/check.sh origin/main` 203 passed、4 skipped；`refreshStatus` 在 node 里核对三种情况；线上：`split.sh data` / `gateway ef2697c`（原 `99e7d47`），网关发出的页面不再含「仅作示意」，数据后端 `inventory_status` 读到 341 条 / 124 组。没在浏览器里登录看。
- **待办**：巡检 agent 换 v1.2；新建 25 组的名称、链接、来源类型、分类等管理员补；lingbot 剩下 8 个包 10-31 那次是 OSS 读挂住，可能再卡（20 分钟没新成员会放弃、记 `.failed`）；`EgoVerse`、`xperience-10m` 下完由下载方把登记改 `ready`。

### 公开数据集巡检与页面巡检状态（2026-11-04，`chongzheng/platform-ds-patrol`）

- **起因**：用户要求公开数据集都下载到同一目录 `/mnt/data/datasets`，希望数据平台据此实时更新统计。现状：数据后端（`dsw-1` `data_service.py`）已经每分钟最多读一次 `_stats/*/summary.json`、每次请求重读盘点，但发现新目录、排扫描、写盘点都是手动的。决定不在后端做自动扫描（OSS 并发上限 8，扫描要几小时到几天），由用户另派的巡检 agent 按协议定时做。
- **协议** `scripts/datasets/PATROL.md`（v1.1，用户已把 v1 发给巡检 agent，v1.1 只多了第 3 节报告格式）：下载方在 `_stats/_incoming/<id>.json` 登记、下完置 `ready`；巡检每 30 分钟一轮，只扫 `ready` 的目录，读进程合计 ≤ 6，扫描命令写进 `_stats/_logs/patrol_queue.sh`（`ds_report.py` 靠它判断完成），汇总 → `ds_apply.py` → `test_dataset_catalog.cjs` 校验 → 原子替换盘点；盘点里没有的新数据集按登记文件追加一组（`ds_apply.py` 按组名匹配，不会自己建组）；每轮写 `_stats/_patrol/latest.json`。
- **页面**（`BanzhiFlywheelWeb` `99e7d47`）：`/api/datasets/status` 加 `patrol`（`datasets.py` `patrol_status`：按 7 种状态计数，`unregistered` / `needs_human` / `missing` 逐条列出，`alerts`，跳过格式不对的条目，和扫描汇总一起每分钟最多读一次）；「盘点与 OSS 扫描进度」标题旁标签：巡检正常 / N 项待处理 / 巡检停了（报告超过一小时没更新）/ 没有巡检，卡片里显示计数、提醒和待处理表。
- **验证**：本仓 `bash scripts/check.sh origin/main`（uv 临时环境，Python 3.11、ruff 0.11.7）202 passed、4 skipped，`test_split.py` 覆盖新字段和格式不对的条目；页面函数在 node 里按正常 / 有待处理 / 停了 / 没有报告 / 没有扫描五种情况渲染核对。没在浏览器里看。
- **部署（11-04 11:1x）**：`split.sh data 99e7d47`、`split.sh gateway 99e7d47`（两处原 `4b97377`，之间只有本次改动），`split.sh status` 服务和两条隧道 up；网关发出的 `index.html` 是新版。`5090-2` 没有 `r2s deploy`（它不回答数据集路由，下次部署顺带）。
- **巡检 agent 现状（11-04 11:07 那一轮）**：已在 `dsw-1` 每轮写 `_stats/_patrol/latest.json` 和 `patrol.log`，但用的是自己的格式（`round_time`、`classification`），页面读到空计数；而且把 35 个协议之前就在、已有盘点组的目录和机构目录（`AgiBot`、`InternRobotics` 等）记成 `unregistered`。协议补了第 2 节第 3 步的判定和第 3 节「页面只读 `at`、`datasets`、`alerts`」，**要用户把第 3 节和这两条发给巡检 agent**，它改格式后页面才有数。下载中：`EgoVerse`、`xperience-10m`；`_incoming/` 还是空的。
- **待办**：确认巡检 agent 按 v1.1 写报告后在网页上看一眼；可选：`ds_apply.py` 直接按登记文件建组，免得巡检 agent 手改盘点 JSON。

### 资产入库页只给仿真平台管理员（2026-11-03 傍晚，`chongzheng/platform-assetstore-admin-only`）

- **起因**：用户发现「资产入库」v3 所有登录账号都看得到；原先只有审核按钮和待审核红点限 `sim_admin`，页面、提交列表和入库记录对任何登录账号或 key 都开放。
- **改动**（`BanzhiFlywheelWeb` 分支 `chongzheng/assetstore-admin-only`，`40ff0e1`）：页面导航和视图只对 `ME.sim_admin` 显示，非管理员不加载 `/api/assets/*`；`asset_store.asset_read`：`submissions` 对非管理员只返回 `by` 是本人的，`submissions/<id>` 看别人的 404，`releases` 只给管理员（403）；`status` / `release` / `blob` 不变，因为 `5090-2` 的 `r2s sync-assets` 用只读 key 读它们。`asset_client.py status` 多列出自己最近 10 次提交和审核结果。`ASSET_STORE.md` 写明可见范围。本仓 `test_asset_store.py` 加了对应断言。gitlink 从 `ff794dd` 升到 `4b97377`，顺带带上已合并的 BanzhiFlywheelWeb #1（任务列表只显示 G1-D 自定义任务）。
- **验证**：本仓 `bash scripts/check.sh`（uv 临时环境，Python 3.11、ruff 0.11.7）201 passed、5 skipped，其中 `test_asset_store.py` 4 passed；`BanzhiFlywheelWeb` 的 `ruff check` / `ruff format --check` 通过；`index.html` 内联脚本 `node --check` 通过。没在浏览器里看页面。
- **部署（11-03 19:4x）**：`5090-2` `r2s deploy df917d1`（原 `66800f0`），`split.sh data 4b97377`（原 `ff794dd`），`split.sh gateway 4b97377`（原 `c99c917`）；`split.sh status` 两条隧道和服务都 up。线上核对：网关发出的 `index.html` 是新版；`/api/items?kind=object` 2374 件物体缺指令名称 0 件（含只登记的 GenieSim 和实物登记，名称来自表）；`r2s sync-assets` 仍正常（v3）。**没在线上验证非管理员视角**：手头两把 key（`/root/.r2s_submit.key` 徐鹤鸣、`asset-sync.key` admin）都是仿真平台管理员，非管理员只看自己的提交、`releases` 403 只由 `test_asset_store.py` 覆盖；下次用普通成员账号登录确认导航里没有「资产入库」。

### 全部物体的指令名称（2026-11-03 下午，`chongzheng/objects-names-all`）

- **范围**：共享库 `5090-2:/data/robodojo-assets/Assets/Object/` 去掉软链接别名后 2860 件：NVIDIA SimReady 1001、AgiBot GenieSim 684、RoboDojo 官方 750（其中 316 件原来没有 `description.json`：麻将、数字、照片、Minecraft 方块等）、Real2Sim 和积木库 425（其中约 210 件以前就有名称，保留不动）。新增 2650 条，格式照旧（大类 + 中英各 3 级，简 → 中 → 详；如 瓶子 / 水瓶 / 农夫山泉水瓶 / 红白标签的农夫山泉透明矿泉水瓶）。大类收敛到约 70 个通用词（杯子、瓶子、水果、零食、工具……）。
- **做法**：每件取一张图：平台渲染图、SimReady 自带缩略图；官方 695 件没图，在 `5090-2:/data/robodojo-runs/names-all-20261103/`（GPU 3/5/7）用 `render_model.py` 渲染了 `out/<id>/preview/00_model.png`（没发布到平台）。按族分 27 批交给子代理看图起名，统一规范和校验脚本（`object_names.problems` + 每批 id 齐全）；合并后全表 `check` 0 问题。改正一处：`Fluid/wuliangye/0000{0..3}` 是粒子液体（倒水任务里的水），00000 原先被平台封面上的五粮液瓶误导，改成大类 液体 / liquid、名称「粒子水」系列，不写颜色（颜色由任务给）；00001–00003 是同一网格，第 3 级只在措辞上不同。
- **代码**：`object_names.py apply` 对没有 `description.json` 的物体目录新建一个只含 `names` 的文件，内容没变的不重写；新命令 `missing ROOT...` 列出表里没有的物体目录（全覆盖退出 0）。`render_model.py` 没有 `object.usdz` 时读 `object.usd` / `object.usdc`（19 件官方物体只有 `.usd`）。`SKILL.md` 同步。
- **运行时影响**：只有用 `<标签>` 占位符的任务会变；上游 54 个榜单任务的指令都是固定句子，不受影响，只有 `general_pickup`（"Pick up the <target> by 10 cm."）以后从名称里取词，不再用整句描述。新建的 `description.json` 只含 `names`，`load_desc_info` 读出的 `description` 为空，和以前没文件时一样。
- **验证**：本机 `bash scripts/check.sh`（uv 临时环境，Python 3.11、ruff 0.11.7）201 passed、5 skipped；`test_object_names.py` 加了新建文件、不重写、`missing` 的用例。`5090-2`：`object_names.py check` 2871 条通过，`missing` 对三个根目录退出 0；`build_overlay.py` 从共享库拷出原文件（逐个和 `.r2s_release.json` 哈希比对，0 处被本地改过）写入名称，得到 `overlay/Assets/...` 下 2653 个要改的文件（清单 `overlay/changed.txt`，跳过 194 个软链接别名目录，免得父路径冲突）；在 `RoboDojo` 环境里用 `load_desc_info` 逐个回读 2653/2653 与表一致，除 `names` 外字段不变，新建 316 个。抽查了二十来件名称和图片对得上。没跑 Isaac 任务。
- **提交**：11-03 18:11 用 `5090-2:/root/.r2s_submit.key`（账号 徐鹤鸣 `xuheming`，用户同意使用）提交，`20261103-181130-d38dc2`，2653 个文件、4.6 MB，状态 pending；命令在运行目录 `submit.log` 旁：`python3 asset_client.py submit $(cat overlay/changed.txt) --root overlay --key-file /root/.r2s_submit.key --note ...`（路径要紧跟 `submit`，放在选项后面 argparse 不认）。客户端收到 502「数据平台后端没有回应」，但后端处理完照常存下了这次提交（见下面第一条问题）。
- **入库**：11-03 种政审核通过，发布为资产库 v3；`5090-2` 同步到 v3 后，共享库三个根目录下表里的 3054 个物体目录（含软链接别名目录）逐个比对 `description.json` 的 `names` 与 `object_names.json` 一致、0 个缺文件，`load_desc_info` 回读 3054/3054 一致，`missing` 为 0。平台详情的「指令名称」一节对官方资产也会出现。
- **补漏（11-03 晚）**：网页上还有 228 件物体只在平台登记、没有资产库目录，所以没有 `description.json`，「指令名称」为空：AgiBot GenieSim 182 件（落地/渲染没过验证，没装库）、实物孪生登记 46 件（建模中或没入库，如 `brown_mug`、`clipboard`、`lounge_chair`）。其中 8 件已在表里，其余 220 件看平台登记图（`state/real2sim/objects/<id>/preview/`、`reference/`）起名，同族 GenieSim 参照表里已有名称；三棱柱积木 `00001`–`00003` 用的是 `quarter.png`（红/蓝/绿），两把 `lounge_chair` 没图，按 `make_lounge_chair.py` 的颜色起名。`server.py` 的 `scan_objects` 在 `description.json` 没有 `names` 时用 `object_names.json` 里的条目（`test_server.py` 加了用例），所以这些物体不用进资产库也能显示，要等本分支合并、`r2s deploy` 后生效。验证：`check` 3091 条通过；`missing` 对共享库三个根目录加 `/data/r2s-platform/state/real2sim/objects` 退出 0；按线上 `/api/items?kind=object` 的 2374 件物体，回退到表后缺名称的 0 件；本机 `check.sh` 201 passed。
- **以后（入口）**：新物体登记时就在表里补条目（平台从表里显示名称），建好后 `check`、`apply`，再按上面的方式提交资产库；`missing` 要同时查共享库三个根目录和平台登记目录。
- **资产库的两个问题（`BanzhiFlywheelWeb/asset_store.py`，未修）**：① `check()` 对每个被改的物体目录都扫一遍整库文件（平方级），一次改上千个物体要超过网关的 120 s `BACKEND_TIMEOUT`，客户端报 502、但提交其实已存下，别重复提交，先用 `GET /api/assets/submissions` 查；② 「没有 USD 模型文件」只在普通文件里找，SimReady 物体的 `.usd` 是指向 `sources/nvidia/` 的软链接（清单记在 `links`），这次 1001 条该警告全是误报。
### 量杯倒豆上海站位登记成测试基准，两次 Motus 评测发布（2026-11-02，`chongzheng/bench-pour-beans-eps380`）

- **用户要求**：这个倒豆的评测（WanVlmMask eps380-38500 的上海场景和站位对齐，10-26；同设置的 EWAM 520v3，11-02）没有记录在仿真平台的测试基准里。用户选的做法：按这次设置登记新基准（实验室 + 办公室两个条目，seed 14 × 10），直接发布两次已跑完的结果。
- **仓库**：从 `chongzheng/eval-motus-lab-beans`（`348c79f`，只在本机，没推、没进 `main`）取办公室配置 `env_cfg/g1d_beans_eps380.yml`、机器人 `env_cfg/robot/g1d_eps380.yml` 和 `_robot_info.json` 一条（实验室那份 `g1d_lab_beans_eps380` 早已在 `main`）。同一提交里 `make_water_cup.py` 的 `GLASS = {}` 没有任何地方赋值，没带过来。
- **平台**（经网关 API，`chongzheng` 临时会话，用完 `end_session`）：
  - 基准 `pour_mcups_eps380@v1`「量杯倒豆 · 上海站位」，已启用：`g1d_pour_beans_measuring_cups` × `g1d_lab_beans_eps380` / `g1d_beans_eps380`，seed 14，各 10 个布局（0–9，灰杯）。孪生：站位、摆放、起始姿态 true，物体 false（灰杯没卷尺实测，红豆是 10-23 的旧参数）。
  - 模型 `wanvlmmask-pourbeans-eps380` v1、`ewam-2krobot15w-pourbeans520v3` v1，权重都是 OSS 路径。11-02 在 dsw-1 核过 sha256：eps380 取 `best_action_l2_38500/pytorch_model/mp_rank_00_model_states.pt`（`6570e7f0…`，和 ModelScope 下载的文件、`pretrained_models/` 那份一致；同目录 `pytorch_model_0.bin` 和 `best_action_l2/` 不是这份），EWAM 取 `checkpoint_step_20000/pytorch_model/mp_rank_00_model_states.pt`（`17087c9a…`）。
  - 评测 `wanvlmmask-pourbeans-eps380-v1-20261026`、`ewam-2krobot15w-pourbeans520v3-v1-20261102`，状态「已完成」，`result.json` 用 `r2s publish` 发布（源在 `5090-2:/data/robodojo-runs/pour-mcups-bench-20261102/`）。任务判据都是 0：eps380 实验室 0/9（进杯 1035 颗，布局 5 达半杯）、办公室 0/8；EWAM 实验室 0/7、办公室 0/8，没有一颗进杯。
- **资产没装共享库**：布局、灰杯 `plastic_cup/00001`（md5 `723c92e6…`）和评测时的房间只在 `5090-6:/data/robodojo-runs/motus-lab-beans-20261023/Assets`。核对过：量杯和共享库一致，但灰杯共享库没有，`real_scene1` 和 `real_scene3/usd/background.usda` 都比共享库旧。照装会改到共享库现有的房间，所以按 `pour_beans@v1` 的先例写进条目说明。要在 `5090-2` 上复现，需要先把这套布局和灰杯换到当前房间下重验，结果可能变化。
- **验证**：`check.sh`（uv 临时环境、ruff 0.11.7）195 passed，75 个失败全是 `test_aurora_integration` 一个测试的子项：新 worktree 没拉 LFS，STL 是指针文件，与本改动无关。任务清单检查、`git diff --check`、两个 YAML 解析另跑通过。平台 API 读回：基准 active、两个条目；两个评测 `benchmark_jobs` 2 条，`auto.result.runs` 按 task + env_cfg 对上。没开浏览器看页面，没 `r2s deploy`（平台不检查 env 配置在不在）。
- **回合视频**（用户要求同步）：拷到 `5090-2:/root/RoboDojo/eval_result/RoboDojo/g1d_pour_beans_measuring_cups/<评测编号>/{g1d_lab/14_lab,g1d/14_office}/<原运行名>/`，策略目录名用评测编号，平台靠它把回合挂到评测上。只放计入结果的有效回合：从主运行里去掉开局被拒的布局（`_result.json` 的 `details` 去掉、`eval_time` 重算，另记 `dropped_layouts`），eps380 办公室布局 8 用 10:27 那次重跑（主运行里那次开局被拒）。暂存目录在 `5090-6:/data/robodojo-runs/motus-lab-beans-20261023/platform_sync/`。`r2s scan` 后平台回合数 +32（9 / 8 / 7 / 8，和 `result.json` 一致），每回合 5 路视频，不缺必需相机。
- **没做**：`rtx5090-180` 的 tmux `ewam-8121` 服务端还在占用 GPU 0（约 20 GB）。

### 蓝色超细纤维家政毛巾两件 + 布料检查脚本；Newton 对比 PhysX 实测（2026-11-02，`chongzheng/objects-microfiber-towel`）

- **用户要求**：按 3 张商品图建 30×30 cm、30×70 cm 的普通家政毛巾，填到平台；随后补充本体称重 25 g、「几乎没有弹性」，要求加对折检查。
- **平台登记**（`5090-2` 上用网关签名调 `PUT /api/items`、`POST/DELETE /api/photo`，和页面发的请求一样，署名「种政（agent 代登记）」、`via: agent`；脚本在运行目录 `registration/`、`register_variant.py`）：本体 `Garment/microfiber_towel/00000`（30×30，孪生，柔性 cloth / physx），质量依据「实测」25 g，尺寸依据「估计」（商品标称，未卷尺量），面密度 277.8 g/m²（25 g ÷ 标称面积），泛化 1 个（尺寸）。`/00001`（30×70）改成本体的尺寸变体：平台上 `twin: false`、无单独登记和照片，资产 `metadata.json` 写 `variant_of`。**登记确认（生成建模 prompt）留给用户在平台上点。**
- **资产**（`scripts/objects/make_microfiber_towel.py` → `Garment/microfiber_towel/0000{0,1}`）：矩形中面网格、约 1 cm 一个节点（961 / 2201 节点），贴图取商品图 3 的毛圈颗粒 + 5 mm 锁边带；质量 25 / 58.3 g（变体按本体面密度）；粒子布料参数从 LeHome 抹布候选值出发调过：拉伸刚度 1e8（几乎不可拉伸；1e4–1e8、64/128 次迭代差别小，物理频率影响大）、粒子摩擦 1.0（0.5 时夹片对折会丢角），未标定。角上布标没建。
- **检查**（`scripts/objects/check_cloth.py`，走 `GarmentObject` + isaacsim `World`，`--physics-hz 300` 即 G1-D 频率）：drop（落桌、复位、再落）、pinch（60×60 mm 夹片捏一边提起 15 cm）、fold（夹爪像手腕一样随半椭圆弧翻转 180°，弧顶比绷直低 40 mm，把 -X 两角放到 +X 两角上，夹片消失）。两件 10 次全部通过：质量读回 25.000 / 58.333 g、复位 0.1 mm、悬垂经纬线最大拉伸 6.4% / 6.1%（p99 1.6% / 1.7%）、滑移 0；对折角误差 2–8 mm（重放 8 / 35 mm）、折后 0.98 倍半长、无层间穿插、回弹 ≤ 1.5 mm。
  - 调对折踩过的坑（都写在脚本注释里）：瞬移或运动学夹片没有速度，摩擦带不动布，所以夹片是 50 kg、关重力、按速度驱动的动态刚体；夹片只平移不转时，夹口处的布折成 U 形、松开后随机翻出或卷回（角误差 6–61 mm），所以要随弧线转；弧线绷直会把折痕拖走 15–30 mm、上层多出的布松开时把角推走，松弛太多（长条 135 mm）则垂下的布先落在下层上回折，定 40 mm；**从两层布之间抽出夹片会把上层整片带走 40–55 mm，抬起上夹片能把节点拉到 66%**（PhysX 粒子摩擦基于位置，夹片每步位移小时粘住粒子，与载荷无关），所以检查用理想化释放（夹片直接消失）。这是机器人任务的释放问题，接折叠 / 擦桌任务时要处理。
  - 重放不再逐位一致（改成速度驱动夹片之后）：悬垂最大差 77 / 161 mm（摆动相位不同），对折 18 / 60 mm；平台约定重放只作诊断（`deformable_check.json` 的 `diagnostics.replay`），不设 1 mm 门槛。
  - 其他坑：旧的 7 项布料套件在 IsaacLab `SimulationContext` 下建不出布料张量视图，原因没查出来，所以用 `World`。粒子布料只能在**物理 0 号卡**、不设 `CUDA_VISIBLE_DEVICES` 跑（其他卡会卡在 zenity 或非法内存访问）。`World` 里的刚体要 `world.scene.add` 才有物理视图。
- **平台和共享库**（2026-11-02 21:08）：两件 `preview/`（封面、`drop_reset` / `grasp_hang` / `fold_release` 诊断视频、5 份报告、`functional_tests.json`、`check.json`；本体另有 `deformable_check.json`）用 `r2s publish` 发布；变体旧的 `deformable_check.json`（27/63 g 时代）移到平台 `state/backups/stale-variant-check-20261102-210936/`。共享库 `Object/Real2Sim/Garment/microfiber_towel/0000{0,1}` 换成 25 g 版（旧版备份 `/data/robodojo-assets/backups/microfiber_towel-before-25g-20261102-210837/`），`r2s scan` 后本体柔性验收 6 项通过、材料标定待验收；变体显示 `variant_of` 和 58.3 g。
- 运行目录 `5090-2:/data/robodojo-runs/microfiber-towel-20261102-150045/`：`ovl2/` 资产，`checks3/` 最终报告与节点，`videos4/` 视频，`run_checks3.sh`、`render_cloth.py`、`finalize_preview3.py`；对折调参记录在 `release*/`、`dragsweep/`、`lift/`、`slack/`、`noopen/`（各目录同名 `.log` / `*.sh`）。
- **同会话的研究结论（没改仓库）**：GenieSim 只在 PR #48 导入了刚体资产、PR #53 复用了布料注入函数（Newton 独立进程、单向代理）。在 5090-2 实测同一夹爪抓 FEM 软块：Newton `SolverVBD` 统一模式开 CUDA graph 比 PhysX FEM 快 2–4 倍、接触更干净，但对接触参数和分辨率很敏感、同配置结果不可复现（刚度 1e4 时 16 次只成功 7 次）；PhysX 默认参数全部成功且逐位可复现，代价是 0.2–1 mm 穿透和细网格单元翻转。结论：继续用 PhysX。记录和视频在 Notion「Real2Sim2Real」下的「2026-11-02｜GenieSim 统一求解器（Newton）vs PhysX：柔体抓取实测」，数据在 `5090-2:/data/robodojo-runs/newton-vs-physx-20261102/`。布料对比（同页「布料对比」，数据 `5090-2:/data/robodojo-runs/cloth-newton-vs-physx-20261102/RESULTS.md`）：Newton 应变小一个数量级、运行间差微米级，但速度优势只有 0–2 倍，且对夹爪有数百牛的非物理反力，用软块的手指增益夹不住；PhysX 实际是单向耦合（布推不动夹爪），用真实质量时局部拉伸大，`garment.py` 默认的每粒子 1e-2 kg（整块布约 10 kg）才稳。毛巾用真实质量，接机器人任务时要注意夹爪感受不到布的力。
- **纸杯 FEM 分支**（`z/platform-deformable-objects`，未合并）：用户选「保留 main 的 `DeformableObject`，移植分支独有内容」并同意在 5090-2 跑 GPU 验证；还没动手，worktree `../RoboDojo-wt-merge-deformable`（分支 `z/merge-platform-deformable-objects`，停在 `origin/main`）。要移植：纸杯三个脚本和登记、Kabsch 位姿 `_get_object_transform`、`Dynamic` 段 FEM 物体的位姿记录（`func_parser.init_state`、`layout_manager.get_instance_pose`），并核实 main 写 kinematic target 在 G1-D 里会不会冻住软体。
- **验证**：本机 `bash scripts/check.sh <与 main 的分叉点>`（uv 临时环境、ruff 0.11.7）170 passed、5 skipped。GPU（`5090-2` 物理 0 号卡）：`run_checks3.sh` 用与提交逐字节相同的 `check_cloth.py`（md5 核对）跑两件各 5 次（drop、pinch、pinch 重放、fold、fold 重放）全部 passed，之前 5 次对折复核（长条 3、本体 2）也全部通过；`finalize_preview3.py` 里用平台的 `deformables.acceptance` 核对过验收结果。
- **下一步**：平台上点「确认登记」；接折叠 / 擦桌任务时要解决真实夹爪的释放（抽出或抬起夹片会带走布），并补揉皱、擦拭、机器人夹持验证；材料要实物悬垂 / 拉伸测试才算标定。分支已合入 `origin/main@0f02b84`（`HANDOFF.md` 冲突手工合并，两边内容都保留），PR 可直接合并。

### 可整合分支收尾（2026-11-03）

- 补充验证：毛巾纯 CPU 几何自检通过（两种尺寸、961 / 2201 节点、三角形绕序、UV、25 g 实测登记）；Eps380 YAML 的 sim / scene / robot / camera 引用均存在，机器人维度注册保持双臂 7+7、夹爪 1+1。新增文件与原分支逐文件一致；beans 合并只有 HANDOFF 差异。
- `chongzheng/bench-pour-beans-eps380`：编译 / JSON（适用时）和完整 scripts/check.sh 通过：201 passed、4 skipped、82 subtests passed，含 ruff、任务清单及 Node 22 目录检查。
- `chongzheng/objects-microfiber-towel`：编译 / JSON（适用时）和完整 scripts/check.sh 通过：201 passed、4 skipped、82 subtests passed，含 ruff、任务清单及 Node 22 目录检查。
- `chongzheng/beans-other-tasks`：编译 / JSON（适用时）和完整 scripts/check.sh 通过：201 passed、4 skipped、82 subtests passed，含 ruff、任务清单及 Node 22 目录检查。
- 分支 `codex/merge-ready-branches-20261103`：整合已存在的 beans 功能历史、毛巾 PR #104 和办公室 Eps380 PR #112。保留 main 最新交接文档、既有资产和平台拆仓约定；不修改生产平台和资产库。
- 毛巾参数尚未实物标定、理想化夹爪释放不等同真实机器人释放，沿用源分支说明；GPU 验证本次不运行（用户约定本机非 GPU 开发环境）。办公室 Eps380 的布局和灰杯仅在源分支所记运行目录中，未因合并安装共享库。
- 下一会话：从最新 main 开始；旧批量资产导入脚本直接写旧共享库路径，仍需迁移当前资产入库流程，RSI 核心冲突和其他任务分支另行处理。

### 塑料收纳盒 `Rigid/plastic_box/00000`（2026-10-28，分支 `z/objects-plastic-box`）

- 平台建模任务（徐鹤鸣 10-28 登记）：PP 方盒，下半白色、上半灰色，151 g，外边长 151.5、内边长 140.2 mm，不要求物理测试。新脚本 `scripts/objects/make_plastic_box.py` 生成 00000 和 6 个泛化变体 00001–00006（`variant_of` 00000；颜色、材质、尺寸、形状都变）。
- 结构：灰色外沿 `/root/visual/band`（外 151.5、开口 140.2，壁厚 5.65 mm，高 27 mm）罩在白色盒身 `/root/visual/model` 上，盒身每边内收 8.5 mm、向底部再收 2.5 mm，平底；外沿内侧下降 8 mm 后接白色内壁的小台阶。高约 100 mm 由正面照片按外沿宽度换算。除两项实测外都是照片估计。碰撞体：24 边形底板 + 三层高度的盒壁分片（00000 共 52 块），顶部不封；脚本断言没有凸包进入盒内空腔、每块 ≤ 64 点。没有实测摩擦，不写摩擦键。
- 验证：`measurements_mm` 两项误差 0；`check_object.py --image-dir` 七件 OK（倾角 0°），`sim.png`、`check.json` 已同步到部署机；和照片的对比图看过，外沿、收腰和圆角一致。`check_object` 的固定灯光比照片亮，预览图里外沿显得偏浅。生成结果在 5090-2 `/data/robodojo-runs/plastic_box-20261028-144657/ovl/Rigid/plastic_box/`；已装共享库 `Object/Real2Sim`（2026-10-29，新增目录、没有覆盖，回滚清单 `/data/robodojo-assets/backups/added-objects-1029-20261029-120207.txt`）。

### 透明扁圆瓶 `Clutter/plastic_bottle/00013`（2026-10-28，分支 `z/objects-plastic-bottle-00006`）

- 平台建模任务（徐鹤鸣 10-28 登记）：透明 PP 瓶，65 g，开口外径 40.1、类椭圆瓶身短边 70、长边 104.1 mm，没有标签，要求瓶盖做成可移除结构、只做静置测试。`make_plastic_bottle.py` 加第三个系列 `OVAL`（`OvalBottle`、`build_oval`）：类椭圆截面（介于椭圆和圆角矩形之间）向底部收到 0.85、底边圆角 13 mm，150 mm 处起宽瓶肩接约 39 mm 的短圆瓶颈，五角星内凹瓶底，壁厚 0.9 mm（按 65 g 反推），透明 PP 加细颗粒法线贴图；半透明白色螺纹盖 Ø44.5 × 24 mm。总高约 235 mm（含盖）由正面照片按宽度换算，除三项实测外都是照片估计。
- 瓶盖：同前两个系列，`Articulation/` 版本 `cap_twist` 拧 1.25 圈、`cap_lift` 升 5.6 mm（螺距 4.5 mm），盖内壁和螺纹尖留 0.2 mm 间隙；6 个变体 00014–00019 瓶口同 00013。
- 验证：`measurements_mm` 三项误差 0；`check_object.py --image-dir` Clutter 七件 OK，`check_bottle_cap.py` Articulation 七件落地和拧开 / 拧回都 OK；`sim.png`、`check.json` 已同步到部署机。00000–00012 的输出和改动前逐文件一致。生成结果在 5090-2 `/data/robodojo-runs/plastic_bottle13-1028-1447/ovl/`（含重新生成的 00000–00012，装库时只拷 00013–00019）；已装共享库 `Object/Real2Sim`（2026-10-29，新增目录、没有覆盖，回滚清单 `/data/robodojo-assets/backups/added-objects-1029-20261029-120207.txt`）。
- 和照片的差异：颗粒纹理比实物均匀、偏磨砂；瓶肩比照片略方；瓶盖顶没有压纹；瓶底星形的尖角偏圆。

### 东方树叶 `Clutter/plastic_bottle/00006`（2026-10-28，分支 `z/objects-plastic-bottle-00006`）

- 平台建模任务（徐鹤鸣 10-28 登记）：东方树叶 500 ml 方瓶，33 g，瓶口外径 39.6、瓶身边长 62.2 mm；登记的高度 20.5 mm 是笔误，用户 10-28 确认为 205 mm（含瓶盖），并要求保留真实瓶盖、做成可移除的结构。在 `make_plastic_bottle.py` 上扩展：`FAMILIES` 分两个系列（00000 农夫山泉、00006 东方树叶），各自的 `measurements_mm` 名称、`variant_of`、满口容积范围和摩擦（00006 没有实测摩擦，不写摩擦键）；`bottle_label.py` 加茶叶插图 `leaves`。顺手修了 `del meta["physics"]["friction"]`：`pc.metadata` 已不写 `friction`，原脚本直接运行会 KeyError。
- 瓶盖：沿用这个脚本的做法，`Clutter/` 是瓶盖固定的单刚体，`Articulation/` 是能拧的版本（`cap_twist` 拧 1.25 圈，`cap_lift` 跟着升 5.6 mm，38 mm 盖的螺距按 4.5 mm 估计）；关节体里的瓶盖拧松后不能完全脱离瓶身。6 个变体瓶口和 00006 一样，同一个瓶盖都能盖。
- 验证：`measurements_mm` 三项误差 0（高度含瓶盖）；`check_object.py --image-dir` Clutter 七件 OK，`check_bottle_cap.py` Articulation 七件落地和拧开 / 拧回都 OK；`sim.png`、`check.json` 已同步到部署机。生成结果在 5090-2 `/data/robodojo-runs/plastic_bottle_00006-1028/ovl/`（脚本同时重新生成了 00000–00005，装库时只拷 00006–00012，不要覆盖共享库里已有的）；已装共享库 `Object/Real2Sim`（2026-10-28，新增目录、没有覆盖，回滚清单 `/data/robodojo-assets/backups/added-objects-1028-20261028-120048.txt`）。
- 10-28 下午按用户反馈重做（原版标签包满整瓶、瓶型不对）：00006–00012 改用新的 `TeaBottle`：大倒角八边形瓶身、短瓶肩、Ø41.6 mm 长瓶颈、白顶透明裙边瓶盖；标签拆成正面、背面、瓶颈前半圈三块，00006 的贴图由脚本在服务器上从参考照片裁剪；00000–00005 输出不变。Clutter 七件 `check_object`、Articulation 七件 `check_bottle_cap` 通过；已覆盖共享库，旧版备份 `/data/robodojo-assets/backups/backup-objects-1028-v1-20261028-143408.tgz`。

### 黑色纸杯 `Clutter/paper_cup/00000`（2026-10-29，分支 `z/objects-paper-cup`）

- 平台建模任务（徐鹤鸣 10-29 登记）：单层纸杯，外壁黑色、杯口和内壁白色，22 g，开口外径 87.9、底部直径 60.5、高度 136.0 mm，杯底有台阶；要求「如果仿真环境支持，做成可以形变的材质」，并做形变测试。本分支是刚体孪生；可形变版本（IsaacLab 官方 `DeformableObject`，PhysX FEM 体积软体）和平台新增的 `deformable` 物体类型另在分支 `z/platform-deformable-objects` 做。
- 新脚本 `scripts/objects/make_paper_cup.py` 生成 00000 和 6 个泛化变体 00001–00006（`variant_of` 00000）；杯型放在只依赖 numpy 的 `scripts/objects/paper_cup_shape.py`（`paper_cup_profile(params)` 返回各关键高度和内外半径函数），形变版本可以直接导入、不用启动 Isaac Sim。直锥杯壁、3.4 mm 白色卷边（圆环）、杯底内凹 10 mm、裙边底部向内折，杯底和杯壁交界有一圈略深的斜面（俯视照片里看到的「台阶」），一条竖向接缝（外侧 0.8 mm 凸条、内侧细线）。外壁哑光黑、内壁卷边和杯底米白，对照照片测过颜色。碰撞体 81 块凸包（落地的裙边环、内凹高度的底板、杯壁和卷边分片），顶部不封，脚本检查没有凸包进入杯腔。除三项实测外都是照片估计。没有实测摩擦，不写摩擦键。UUID 种子用 `robodojo/clutter/paper_cup/<n>`，和 `make_school_tableware.py` 的旧 `Rigid/paper_cup` 不冲突。
- 验证：`measurements_mm` 三项误差 0；`check_object.py --image-dir` 七件 OK（倾角 0°），`sim.png`、`check.json` 已同步到部署机；和照片的对比图看过，外形、卷边、接缝和颜色一致。生成结果在 5090-2 `/data/robodojo-runs/paper_cup-20261029-135314/ovl/Clutter/paper_cup/`；已装共享库 `Object/Real2Sim`（2026-10-29，新增目录、没有覆盖，回滚清单 `/data/robodojo-assets/backups/added-objects-1029-paper_cup-20261029-154704.txt`，同一清单里还有形变版 `Dynamic/paper_cup/00000`）。

### 易拉罐 `Rigid/soda_can/00006`（2026-10-28，分支 `z/objects-cup-can-1028`）

- 平台建模任务（种政 10-28 登记，附平台生成的 `modeling_prompt.md`）：零度可乐细长罐，已开罐，13 g，直径 57.7、高度 146.5 mm，要求「开口要建模正确」。新脚本 `scripts/objects/make_soda_can.py` 生成 00006 和 6 个泛化变体 00007–00012（涂装、材质、尺寸、形状都变）；00000–00005 是导入的网格，不受影响。
- 结构：罐身中空（罐底拱顶 + 直筒 + 收颈 + 卷边）；罐盖低于卷边约 6 mm、带沉槽，由 4 块凸板拼成、留出倒饮口，从开口能看到深色内壁；拉环立起 80°，有指孔和铆钉。碰撞体：罐底 + 罐壁分片 + 罐盖 4 块（开口处留空）+ 拉环；脚本自检确认罐内空腔和开口上方没有碰撞体。`measurements_mm` 的高度到卷边顶、不含拉环（包围盒含拉环，高 160.6 mm）。没有实测摩擦，不写摩擦键。
- 验证：`measurements_mm` 两项误差 0；`check_object.py --image-dir` 七件 OK，`sim.png`、`check.json` 已同步到部署机。`modeling_prompt.md` 列的碰撞通道、夹持等检验按用户定的流程没做。生成结果在 5090-2 `/data/robodojo-runs/objects-1028/ovl/Rigid/soda_can/`；已装共享库 `Object/Real2Sim`（2026-10-28，新增目录、没有覆盖，回滚清单 `/data/robodojo-assets/backups/added-objects-1028-20261028-120048.txt`）。
- 10-28 下午按用户反馈重做（原版开口是方的、涂装是格子带）：罐盖改成带泪滴形孔的整块网格，碰撞体为围绕开口的 32 个扇形凸包；加压入罐内的盖板、双孔拉环；涂装由新文件 `scripts/objects/soda_can_label.py` 从三张参考照片展开成贴图（打包进 usdz）。七件重新 `check_object` 通过，开口和空腔探针内没有碰撞体；已覆盖共享库，旧版备份 `/data/robodojo-assets/backups/backup-objects-1028-v1-20261028-143408.tgz`。
- 10-28 傍晚第三轮（用户批准参考网络图像）：查到这款是 FIFA 2026 德国队主题罐，但网上只有 500×322 的合成小图（来源记在 5090-2 `/data/robodojo-runs/soda_can-v2-20261028-121910/web/sources.txt`），只用来核对布局，没有用网络像素。照片展开贴图去反光、红黄压成纯色；照片没拍到的约 50° 侧面为纯红。罐盖和卷边改为深一些的拉丝铝，拉环加大到 13 × 21.8 × 1 mm 并转向参考视角。七件重新 `check_object` 通过；已覆盖共享库，上一版备份 `/data/robodojo-assets/backups/backup-soda_can-v2-20261028-151210.tgz`。

### 塑料杯 `Rigid/plastic_cup/00001`（2026-10-28，分支 `z/objects-cup-can-1028`）

- 平台建模任务（种政 10-28 登记）：半透明蓝色 PP 杯，24 g，开口外径 80.2、底部直径 54.8、高度 132.6 mm。新脚本 `scripts/objects/make_plastic_cup.py` 生成 00001 和 6 个泛化变体 00002–00007（`variant_of` 00001）；00000 仍由 `make_water_cup.py --plastic` 生成。杯型复用 `make_metal_cup.Cup`（薄壁锥形、卷边、杯底内凹；碰撞体底板 + 杯壁分片，杯口不封），只换材质：半透明用 OmniSurface（乳白份额 + 透射染色），透明用 OmniGlass，不透明用 OmniPBR。没有实测摩擦，不写摩擦键。
- 验证：`measurements_mm` 三项误差 0；`check_object.py --image-dir` 七件 OK（倾角 0°），`sim.png`、`check.json` 已同步到部署机。生成结果在 5090-2 `/data/robodojo-runs/objects-1028/ovl/Rigid/plastic_cup/`；已装共享库 `Object/Real2Sim`（2026-10-28，新增目录、没有覆盖，回滚清单 `/data/robodojo-assets/backups/added-objects-1028-20261028-120048.txt`）。
- 10-28 下午按用户反馈重做（原版渲染成不透明蓝）：不再复用 `make_metal_cup.Cup`，自带杯型（圆唇、内底台阶、圈足）；材质改为 OmniSurface 80% 透射 + 体积吸收（RTX 实时模式下 OmniGlass 的 frosting 不生效；原版把透射染成和杯壁同样的深蓝，所以看着不透明）。七件重新 `check_object` 通过；已覆盖共享库，旧版备份 `/data/robodojo-assets/backups/backup-objects-1028-v1-20261028-143408.tgz`。

### iPhone 17 Pro Max `Rigid/iphone_17_pro_max`（2026-10-27，分支 `z/objects-iphone-17-pro-max`）

- 用户要求：不给照片和参数，靠互联网资料建 iPhone 17 Pro Max，只做颜色泛化，国行重量，黑屏。没有平台登记，按用户同意的方式由 agent 写 `real2sim/objects/Rigid/iphone_17_pro_max/00000/spec.json`（`notes` 写明来源），不放参考照片（苹果图片有版权）。
- 资料：苹果官网技术规格（163.4 × 78.0 × 8.75 mm、国行 231 g、银色 / 宇宙橙 / 深蓝色）；苹果开发者网站公开的 iPhone 17 Pro Max 尺寸图（`developer.apple.com/accessories/dimensional-drawings/`，2025-09-09，给配件厂商的工程图，带专有声明，PDF 和截图只放在 5090-2 `/data/robodojo-runs/iphone_ref/`，不入库）：平面圆角（7 个点，拟合成指数 3.17 的超椭圆）、凸台 2.55 mm、镜头玻璃再高 1.88 mm、三颗 Ø16.20 镜头与闪光灯 / 传感器 / 麦克风位置、按键位置和长度、灵动岛宽度；Apple Newsroom 产品图取色和看结构（凸台是铝，背面下部是哑光玻璃）。
- 模型：Z 朝屏幕，屏幕朝上放时压在镜头上倾斜约 1.95°（和真机一样）；铝框 + 黑色盖板玻璃 + 凸台 + 镜头 + 背板 + 侧键 + USB-C，5 个凸包（机身、凸台、三颗镜头，最大偏差 1.47 mm）；`visual.color_parts` 只含铝件。三种配色几何相同，00001、00002 写 `variant_of`。
- 验证：`measurements_mm` 高 163.4、宽 78.0、厚 8.75 与官方一致；`check_object.py --image-dir` 三件 OK，`sim.png`、`check.json` 已同步到部署机。生成结果在 5090-2 `/data/robodojo-runs/iphone_17_pro_max-20261027-114110/ovl/Rigid/iphone_17_pro_max/`，未装共享库。

### 陶瓷杯 `Rigid/ceramic_cup`（2026-10-23，分支 `z/objects-ceramic-cup`）

- 平台建模任务 `real2sim/objects/Rigid/ceramic_cup/00000/spec.json`（徐鹤鸣 10-23 登记）：黑色釉面陶瓷杯，112 g，杯口外径 73.1、杯底 58.4、杯高 92 mm，外壁阶梯状圈层。新脚本 `scripts/objects/make_ceramic_cup.py` 生成本体和 6 个泛化变体 `00001–00006`（`variant_of` 本体；颜色、釉、尺寸、形状都变，宽度 ≤ 80 mm）。
- 几何：外壁 7 圈往上逐级外扩（台阶边缘倒圆 1.5 mm），内壁光滑锥面，圆唇、圈足、内底圆角；`visual/model` 外壁和杯底，`visual/inside` 杯口、内壁和内底，`visual.color_parts = ["model"]`。碰撞体：实心底座到内底 + 杯壁分片，杯口不封；高度方向容差 1.3 mm，1.2 mm 的小台阶不单独建凸包（本体 37 个凸包）。没有实测摩擦，不写摩擦键。
- 验证（按用户定的流程：不做抓取等物理检验）：生成脚本几何自检通过，`measurements_mm` 三项误差 0（容积约 219 ml）；`check_object.py --image-dir` 七件全部落地直立（倾角 0°），`sim.png`、`check.json` 已同步到部署机 `real2sim/objects/Rigid/ceramic_cup/0000{0..6}/preview/`。生成结果在 5090-2 `/data/robodojo-runs/ceramic_cup-20261023-172750/ovl/Rigid/ceramic_cup/`，未装共享库。

### 金属杯 `Clutter/metal_cup`（2026-10-23，分支 `z/objects-metal-cup`）

- 平台建模任务 `real2sim/objects/Clutter/metal_cup/00000/spec.json`（徐鹤鸣 10-23 登记）：铝杯，外壁和杯底白色、内壁反光金属，65 g，开口外径 80.2、杯底外径 57.3、高 105.4 mm。新脚本 `scripts/objects/make_metal_cup.py` 生成本体和 6 个泛化变体 `00001–00006`（`variant_of` 本体；颜色、材质、尺寸、形状都变，宽度 ≤ 80 mm）。
- 几何：上宽下窄直壁 + 外卷杯口（卷边算进开口外径）、杯底内凹、内底中心凸台；`visual/model` 是白色外壁和杯底，`visual/inside` 是卷边、内壁和内底（金属）；`visual.color_parts = ["model"]`。碰撞体是 24 边底板加杯壁分片（2 mm，从外表面向内），杯口不封。没有实测摩擦，不写摩擦键。
- 验证：只做了生成脚本里的几何自检（绕序、凸包 ≤ 64 点且不侵入杯腔、底面平），`measurements_mm` 三项与实测误差 0（容积约 340 ml）。**用户要求这次不接入仿真验证**：没跑 `check_object.py` 和物理检验，平台上「物理检验」会显示未完成。渲染图用不做物理的 `scripts/objects/render_preview.py` 出（相机、灯光、输出路径同 `check_object.py --image-dir`，物体固定不动、不写 `check.json`），已同步到部署机 `real2sim/objects/Clutter/metal_cup/0000{0..6}/preview/sim.png`；`scripts/objects/render_lights.py` 出日光、暖色室内、逆光三种灯光的对比图（隔离目录 `checks/render/`），目测无穿透、黑面、反光错误。生成结果在 5090-2 `/data/robodojo-runs/metal_cup-20261023-164736/ovl/Clutter/metal_cup/`，未装共享库。

### 收纳篮 `Rigid/basket/00000`、`00001`（2026-10-29，分支 `z/objects-basket`）

- 平台建模任务（徐鹤鸣 10-29 登记，两只都是 PP 镂空收纳篮，不要求物理测试，要求孔洞和实物对应）。两只同时登记，变体编号排在后面：00000 的变体是 00002–00007，00001 的变体是 00008–00013。两只由两个子代理并行建，各写一个生成脚本。
- 奶白篮 00000（`scripts/objects/make_basket_cream.py`）：266 g，长 358、宽 253、高 96 mm。manifold3d 布尔：圆角矩形环做底脚、外扩的篮壁和卷边，再减去内腔；两端短边各一个 66 × 20 mm 把手槽，上面是灰色把手嵌件（单独网格 `visual/grips`，带两排凸点）。孔都是外观网格里的真实通孔：壁孔 311 个（约 6 mm，交错 7 排，只在四角附近成片，长边中部实心，短边把手槽两侧有孔、槽下实心），底孔 253 个（12 mm 方格 24 × 15，孔区轮廓逐行拟合俯视照片，孔径从中心 7 mm 渐变到边缘 4.6 mm，中间椭圆实心块里有 3 个孤孔）。碰撞体 41 块实心凸包（底板、20 块篮壁、20 块卷边；孔和把手槽不开、把手不建），顶部不封，脚本检查没有凸包进入内腔。除三项实测外都是照片估计（孔径、孔距约 ±1 mm）。没有实测摩擦，不写摩擦键。
- 验证：`measurements_mm` 三项误差 0；`check_object.py --image-dir` 七件 OK（倾角 0°），`sim.png`、`check.json` 已同步到部署机；和照片的对比图看过，外形、颜色、把手和孔的分布一致，底孔比照片显得淡（照片里篮底下是阴影）。生成结果在 5090-2 `/data/robodojo-runs/basket_00000-20261029-121631/ovl/Rigid/basket/`；已装共享库 `Object/Real2Sim`（2026-10-29，新增目录、没有覆盖，回滚清单 `/data/robodojo-assets/backups/added-objects-1029-basket-20261029-130813.txt`）。
- 浅蓝篮 00001（`scripts/objects/make_basket_blue.py`）：178 g，长 338、宽 258、高 84 mm（含口沿）。每面墙按 2D 条带开孔后贴到内外两层外倾曲面上，孔都是真实通孔：长边每面 4 排 × 20 列 = 80 孔，短边每面 4 排 × 15 列、中间上两排 5 列换成 68 mm 宽圆角把手槽（带内唇）= 50 孔，最下一排比最上一排略窄；孔数按照片数过，脚本不一致就不写出。实心底面带浅肋和中心圆点；口沿短边外伸 14 mm、长边 5 mm，带 7 mm 下翻边，四角有下垂 26 mm 的小垂片。碰撞体 46 块实心凸包（篮壁、底板、口沿、垂片；孔和把手槽不开），顶部不封。除三项实测外都是照片估计。没有实测摩擦，不写摩擦键。
- 验证：`measurements_mm` 三项误差 0；`check_object.py --image-dir` 七件 OK（倾角 0°），`sim.png`、`check.json` 已同步到部署机；和照片的对比图看过，孔的排布、把手槽、口沿和垂片、颜色一致。没建：透过把手槽看到的口沿下加强筋、底面的压印文字、轻微半透明。生成结果在 5090-2 `/data/robodojo-runs/basket_00001-20261029-121714/ovl/Rigid/basket/`；已装共享库 `Object/Real2Sim`（2026-10-29，新增目录、没有覆盖，回滚清单 `/data/robodojo-assets/backups/added-objects-1029-basket-20261029-130813.txt`）。

### 物体资产分支整合（2026-11-03）

- 本次从最新 main 整合物体资产分支，保留当前平台拆仓和服务器运维约定；原分支的资产记录见本节后续条目。
- `z/objects-plastic-box`：Python 编译、登记 JSON / ID 和完整 scripts/check.sh 通过（201 passed、4 skipped、82 subtests passed）。
- `z/objects-plastic-bottle-00006`：Python 编译、登记 JSON / ID 和完整 scripts/check.sh 通过（201 passed、4 skipped、82 subtests passed）。
- `z/objects-paper-cup`：Python 编译、登记 JSON / ID 和完整 scripts/check.sh 通过（201 passed、4 skipped、82 subtests passed）。
- `z/objects-cup-can-1028`：Python 编译、登记 JSON / ID 和完整 scripts/check.sh 通过（201 passed、4 skipped、82 subtests passed）。
- 验证：收纳篮已通过 Python 编译、ruff 0.11.7 / format、登记 JSON / ID 检查和 scripts/check.sh（201 passed、4 skipped、82 subtests passed；Node 22）。首次检查因 LFS 指针及旧 Node 失败，恢复共享 LFS 缓存中的 75 个模型文件并改用 Node 22 后通过；未改模型内容。5 条分支均已逐项通过相同的完整 CPU 检查。未运行 GPU 建模和仿真（本机非 GPU 开发环境），未部署平台或改共享资产库。
- 交付：5 条原分支的历史均保留为合并父提交；核对 60 个源文件版本、11 份登记 ID 和 34 张 LFS 参考照片，README 和 ASSETS 原有条目均保留，现有任务、平台和子模块版本未改。main 以快进方式推送；只删除确认已被 main 包含、无开放 PR 且 SHA 未变的原分支。历史资产装库和 GPU 结果来自原分支记录，本次未重验。下一会话从最新 main 开始，其余资产 / 毛巾 / RSI 分支仍需单独评审。

### 平台网页拆成独立仓库 BanzhiFlywheelWeb（2026-11-03 下午，`chongzheng/platform-web-split`）

- **用户要求**：把 BanzhiFlywheel 的网页代码拆出一个 BanzhiFlywheelWeb；范围选「页面 + 网关 + 数据平台后端 + 资产库 + `core.py` 移到新仓，仿真后端留主仓，主仓用子模块」，GitHub `Zheng-Chong/BanzhiFlywheelWeb` 私有，保留历史。
- **新仓**（`ff794dd`）：`git filter-repo` 从 `origin/main@bdfb1ab` 只取 13 个文件的历史（223 个提交），放在仓库根：`index.html`、`gateway.py`、`core.py`、`data_service.py`、`datasets.py`、`asset_store.py`、`asset_client.py`、`split.sh`、`state_backup.sh`（`dsw-1` 的 `run.sh` 从数据后端 release 里调它）、`SPLIT.md`、`ASSET_STORE.md`、`DATASET_INVENTORY.md`、`test_dataset_catalog.cjs`。加了 `README.md`、`AGENTS.md`（指回主仓规则）、`pyproject.toml`（ruff）、CI（ruff、`py_compile`、`bash -n`、`node test_dataset_catalog.cjs`）。`split.sh` 改成打包整个仓库（`git archive <sha>`，不再 `--strip-components=2`），release 目录结构和以前一样；`<sha>` 从此是新仓的提交。页面和 `ASSET_STORE.md` 里的 `asset_client.py` 路径改成 `BanzhiFlywheelWeb/asset_client.py`。
- **主仓**：删掉这 13 个文件，加子模块 `BanzhiFlywheelWeb`（https 地址，`branch = main`）。`server.py` 把 `BanzhiFlywheelWeb/` 加进 `sys.path`（`import core`、`datasets`），单机时从那里提供 `index.html`。联调测试 `test_split.py`、`test_asset_store.py`、`test_server.py` 留在主仓。`ops.sh deploy` 读这个提交指向的 web 提交，`git archive` 到 release 的 `BanzhiFlywheelWeb/`，对象不在 `$R2S_GIT` 时报错并给出 push 命令；拆分前的提交没有子模块，照旧（回滚可用）。`sync-assets` 优先用 `BanzhiFlywheelWeb/asset_client.py`，旧 release 退回旧路径。`check.sh` 要求子模块已初始化，跑 `BanzhiFlywheelWeb/test_dataset_catalog.cjs`；`pyproject.toml` 的 ruff 排除子模块；CI 用新仓的只读 deploy key（仓库 secret `BANZHI_FLYWHEEL_WEB_DEPLOY_KEY`，新仓 deploy key「BanzhiFlywheel CI (read-only)」）拉子模块。README、CLAUDE、AGENTS、`ds_sync.sh` 的路径和部署说明已改。
- **验证**：新仓本机 ruff、`py_compile`、`bash -n`、`node test_dataset_catalog.cjs` 通过；主仓 `bash scripts/check.sh origin/main`（uv 临时环境）201 passed、4 skipped；本机模拟 `ops.sh deploy` 的打包步骤（主仓提交和 web 提交推进同一个裸仓库后 `git archive`），release 里 `BanzhiFlywheelWeb/` 有完整文件。没有登录线上，没有部署。
- **上线**（11-03 16:4x–16:5x，用户确认）：[PR #162](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/162) squash 合并 `66800f0`（合并前 `main` 上这些文件没有新改动）。仿真后端：主仓提交推到 `5090-2:/root/RoboDojo` 的 `incoming-main`，web 提交推到 `refs/web/ff794dd…`，用新提交里的 `ops.sh` 部署（`/tmp/ops-split.sh deploy 66800f0`，上一个 `91f65b7`），release 里 `BanzhiFlywheelWeb/` 完整，`/usr/local/bin/r2s` 现在指向新 `ops.sh`，以后照常 `r2s deploy`（先把子模块指向的 web 提交推到 `refs/web/<sha>`，否则 `deploy` 报错并给出命令）。网关、数据后端：新仓 `bash split.sh gateway ff794dd`（上一个 `bdfb1ab`）、`split.sh data ff794dd`（上一个 `3c9ab41`，数据后端相关文件自那以后没改过）。
- **上线后核对**：`split.sh status` 两个服务和两条隧道都在；公网页面 200 且是新页面（含 `BanzhiFlywheelWeb/asset_client.py`）；未签名的 `/api/me`、两个后端都 401；在阿里云用网关密钥签普通身份：仿真 `/api/info` 200，数据 `/api/_health`、`/api/datasets/inventory`、`/api/datasets/status` 200（数据后端按设计拒绝网关的 `system` 身份，回 401）；`r2s-platform` 和资产定时器 active，平台日志有正常请求；`r2s sync-assets --dry-run` 用新路径的 `asset_client.py`，资产库 release 2、0 个待同步。没有登录网页点。回滚：`ssh 5090-2 r2s rollback`（回 `91f65b7`，拆分前的 release 自带这些文件）、新仓 `split.sh rollback gateway|data`。
- **以后改网页**：在新仓开分支、PR；合并后网关 / 数据后端直接从新仓 `split.sh` 部署；主仓需要时（仿真后端单机模式、联调测试、接口改动）更新子模块指针并跑 `check.sh`。还开着的主仓分支里改 `index.html` 等文件的，要改到新仓提 PR。
- **风险**：主仓是私有的，新仓也是私有的，每个人 clone 后要 `git submodule update --init BanzhiFlywheelWeb`，需要有新仓的访问权限（协作者要另加）。主仓旧的 13 个文件的历史还在，新仓里同一段历史的提交号不同。

### 测试基准级别按泛化自动算（2026-11-03 下午，`chongzheng/platform-bench-level-derived`）

- **用户问题**：列表「级别」有的 L1、有的 G3，标准是什么。原来是手填文本，平台不校验：定义是 G0–G3 = 所有维度同为 L0–L3、D = 只动一个维度，但线上 9 个基准没有一个各维度同档，各人各填（`block_pattern`/`block_sort` 填 L1，不在选项里；`pour_beans` 等填 L0 但空间是 L2；`robodojo@v1` 填 G3 但空间 L1、相机 L0）。
- **改动**（只改 `index.html`）：`benchLevel` 按 `generalization` 算：各维度同档显示「Gn 名称」（全 L0 时按孪生检查显示「G0 孪生」或「G0（孪生待对齐）」），只动一个维度显示「D 只变<维度>」，其余「混合」，没写泛化显示「泛化未写」；详情里「级别」改成只读；新建表单的下拉改名「按等级预填泛化」，只用来预填各维度，不再存 `level`。已有记录的 `level` 字段和 `benchmarks.py` 默认记录里的 `level` 不动（页面不再读它）。
- **线上会显示**：`blocks@v1`、`pour_beans@v1/v2`、`pour_half@v2`→ 按各自泛化（空间 L2 单维的是「D 只变空间关系」，`pour_beans` 空间 L2 + 场景 L1 是「混合」，`pour_half@v2` 全 L0 是「G0（孪生待对齐）」），`pour_mcups_eps380@v1`「D 只变场景视觉」，`block_pattern`/`block_sort`/`robodojo`「混合」。
- **校验**：页面脚本 `node --check`；`benchLevel` 用 7 组档位单测；本机临时平台列表和详情核对（积木、倒豆「D 只变空间关系」，RoboDojo「混合」）；`bash scripts/check.sh origin/main` 199 passed。
- **上线**：`split.sh gateway c65b9b7`（之前 `304bd5a`，只差这次改动；后端不用动），网关 active、页面含新代码、未登录 `/api/me` 401；没有登录线上页面看。

### RoboDojo 官方测评和官方数据录入平台（2026-11-03 下午，`chongzheng/platform-robodojo-official`）

- **用户要求**：把 RoboDojo 的测评录成一个测试基准，RoboDojo 数据集录成平台的一个数据集。
- **测试基准 `robodojo@v1`「RoboDojo 官方测评」**（`benchmarks.py` 的 `DEFAULTS`，启用）：上游 54 个任务（`task_inventory.py` 去掉 `g1d_`），`arx_x5`、seed 0，`layouts` = `_task.yml` 的原生 `eval_nums`（25 或 50，共 2100），即 `robodojo.sh benchmark --eval-num native`；场景 `robodojo_default`，级别 G3。泛化：空间 L1、场景 L3、物体 L3、相机 L0、语言 L3，取各任务最高档（12 个 `_random` 换训练没用过的实例并加 Clutter；8 个 open 任务没有训练数据；34 个基础任务同分布）。共享库 `Eval_Layout/RoboDojo/arx_x5/0` 54 个任务的布局都在。
- **数据集 `robodojo@v1`「RoboDojo 官方数据」**（`sim_datasets.py` 的 `DEFAULTS`，已发布）：`registry.json` 新增 35 条 `robodojo_official_<task>_100`（34 个基础任务 + 演示任务 `dlc`，各 100 条），条数帧数是 11-03 从 Hugging Face `RoboDojo_lerobot_v30_video/meta/episodes` 按任务数的，合计 3500 / 1856102，和 `meta/info.json` 一致。这 35 条是上游数据，`code`、`acceptance` 写明不是本仓库生成；`dlc` 不在平台任务里，点它的任务链接会显示记录不存在。数据产品的数据集目录里本来就有 RoboDojo（盘点 `robodojo` 组），没动。
- **校验**：两条默认记录过了 `benchmarks.error` / `sim_datasets.error`，54 个条目的回合数和 `_task.yml` 逐个比对一致；`test_server.py` 的默认记录数 2 → 3，任务列表加上上游任务；`bash scripts/check.sh origin/main` 199 passed / 5 skipped。
- **上线**：11-03 `r2s deploy 9e935a9`（之前跑的是 `11cf51c`，是它的祖先），页面不用改、网关没动。后端启动时 `seed_defaults` 写入了两条记录：线上库里 `benchmark robodojo@v1` 启用、54 个条目、场景 `robodojo_default`，`simdataset robodojo@v1` 已发布、35 份，发布目录的 `registry.json` 里 35 份都找得到。没有登录页面看效果。还没有模型在这个基准上的评测。

### 提交评测单页、基准 repeats、可检索下拉（2026-11-03 下午，`chongzheng/platform-eval-wiz-one-step` / `platform-bench-repeats`）

- **用户要求**：提交评测不要再单独展示/选择数据集；模型与测试基准不必分两步骤；每个布局重复次数应写在测试基准里，提交评测不用每次填；模型/版本/基准下拉要能输入关键词检索（不区分大小写）。
- **改动**：`EVAL_WIZ` 收成一步，训练数据从版本读取（[PR #147](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/147) 合并 `11cf51c`）。去掉提交表单里的「回合」区块；基准加 `repeats`（默认 3）和 `expert`，提交评测时服务器从基准抄进 `reg`；基准详情/新建可编辑这两项。提交评测的模型、版本、基准改用 `spick` 可检索下拉（`toLowerCase()` 匹配 id 和显示名）。
- **验证**：`pytest src/real2sim_platform/test_server.py` 20 passed；页面脚本 `node --check`；`ruff check` benchmarks/server。
- **上线**：单页评测 **11-03 14:4x** `r2s deploy 11cf51c`、`split.sh gateway 11cf51c` 已上线。`repeats`/`expert`/`spick` **[PR #150](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/150) 合并 `b32df4d`，11-03 14:5x** `r2s deploy b32df4d`、`split.sh gateway b32df4d` 已上线。

### 测试基准列表截断任务条目（2026-11-03 下午，`chongzheng/platform-bench-jobs-brief`）

- **用户要求**：测试基准列表里任务条目太多时行太高，最多显示 5 条，超过则显示 `… 共 N`。
- **改动**：`index.html` 增加 `benchJobsBrief()`，`viewBenchmarks()` 表格「任务条目」列改用该函数（详情抽屉仍显示完整表）。11-03 下午：改为与任务页一致的 `chips` + `tag` 胶囊展示，最多 5 个任务名，超出用 `共 N 条` 汇总标签（`title` 悬停看全部）。
- **验证**：未跑自动化（纯前端展示）。
- **上线**：[PR #151](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/151) 合并 `304bd5a`，**11-03 15:0x** `split.sh gateway 304bd5a`（仅网关）。胶囊样式 [PR #154](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/154) 合并 `423f638`，**11-03 15:1x** `split.sh gateway 423f638`。

### 发版抽屉：版本号、DSW 权重路径、训练数据选数据集（2026-11-03，`chongzheng/platform-model-version-form` / `-version-edit`）

- **用户要求**：版本不要固定 v1，自己填（1.1、1.1.0、1.1.0.post）；「短名」改「版本标题」；推理代码可以是代码仓，也可以是 PAI OSS / NAS 路径；权重不收 `oss://`，收 `/mnt/data`、`/mnt/workspace`；训练数据从平台数据集里选。11-03 下午：不要「发出后只能再发一版纠错」，详情「编辑」时版本字段也要能改；自定义版本号显示要带 `v`（存 `0.0.0` 显示 `v0.0.0`）。
- **改动**：版本加 `name`（版本号，`[0-9A-Za-z][0-9A-Za-z._+-]{0,31}`，同模型不重复，新版本必填；导入的版本可不填）；内部序号 `version` 不变，评测 `model_version`、成功率图、评测关联都还按序号，旧数据不迁移，显示用 `v` + `name`（没有 `name` 就 `v<序号>`）。**11-03 下午**：`PATCH /api/model-version`（`id` + 序号 `version` + 要改的字段），登记人或仿真平台管理员可改版本元数据（导入的版本不能改版本号/权重）；详情点「编辑」时模型和各版本（非导入）都出表单，改动即保存。去掉页面里「版本发出后不改」的提示。权重只收 `/mnt/(data|workspace)/…`（`dsw-share1` 上 `/mnt/data` 是 ossfs，`/mnt/workspace` 是 NAS），填 `oss://ai-yw2030-oss/2030-EAI/…` 会提示对应的 `/mnt/data/…`；旧版本的 `oss://` 权重照常显示和出 Prompt，未改路径时 PATCH 也允许保留。训练数据：版本存 `train_dataset`（未弃用的数据集）或 `train_external`，二选一必填；发新版本预填上一版的；提交评测按版本的训练数据预选（旧版本只有 `train_data` 的仍按采集数据名匹配）。申请的 `version` 写版本号，评测编号也用它（`openwam-alpha-v1-2-20261103`）。Prompt 第 0 步和步骤 1 对 DSW 路径直接 `ls` / 中转。11-03 午间用户要求推理代码和权重一样用单行输入框：改成 `<input>`，提示里写推理入口、启动命令和环境放仓库 README 或备注（老版本多行的预填时并成一行）；模型详情里「模型」（显示名称、介绍）移到最上面，「提交评测」从抽屉顶部移到每个版本卡片里，点哪个版本就预选哪个版本（`openNewEval` 加 `ver` 参数）（单行输入框是 [PR #139](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/139)，版本卡片里提交评测是 [PR #140](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/140)；11-03 12:0x 用户确认后 `r2s deploy 7e10a73`、`split.sh gateway 7e10a73` 已上线）。之后用户要求模型详情只读：权重和推理代码一样显示纯文本（不带复制按钮）；显示名称、模型介绍平时是纯文本，右上角「删除」旁加「编辑」，点了才出输入框（改动即保存），再点「完成」回到只读（`UI.modelEdit`，换记录或关抽屉时清掉）。[PR #142](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/142)，11-03 12:3x `r2s deploy 0b3009b`、`split.sh gateway 0b3009b` 已上线。**用户约定（11-03）**：这类平台页面小改，合并后直接部署网关 + 5090-2，不用再问；部署前仍先看 `<线上 sha>..<新 sha>` 有没有夹带别的会话没上线的改动，有就先问。
- **验证**：`pytest src/real2sim_platform/test_server.py` 20 passed（含 `PATCH /api/model-version`）；`ruff check`；页面脚本语法检查。[PR #146](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/146) 合并 `7c3aa50`，**11-03 14:3x** `r2s deploy 7c3aa50`、`split.sh gateway 7c3aa50` 已上线。
- **上线**：[PR #136](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/136) 合并 `3a90e1a`，11-03 11:2x 用户确认后 `r2s deploy 3a90e1a`（5090-2 后端，从 `40655f6` 升，顺带带上 #135 自助注册的后端部分）、`split.sh gateway 3a90e1a`（网关，从 #135 的 `0096bce` 升）；线上页面已是新发版抽屉。回滚：`ssh 5090-2 r2s rollback`、`split.sh rollback gateway`。

### 平台状态备份到 dsw-1、回合目录移进状态目录、定时同步补回删掉的资产（2026-11-03 上午，`chongzheng/platform-state-guard`）

- **用户问**：`5090-2` 上还有什么被改了会影响网页？答：平台数据库和状态目录（没有定时备份）、共用工作区里的 `/root/RoboDojo/eval_result`（质检回合和视频）、共享库里被删的已入库文件（定时同步不补）、配置和密钥。用户同意先做前三项（「只许平台写状态目录」要换掉大家都用 root 的做法，没做）。
- **改动**：
  - `state_backup.sh`（新，在 `dsw-1` 跑）：经 `dsw-1` 到 `5090-2` 的直连，SQLite 在线备份 `platform.sqlite3` 后 gzip，`rsync --link-dest` 拉 `real2sim/`、`eval_result/`（5090-2 一侧 `nice` + `ionice`），存 `/mnt/workspace/r2s-backups/5090-2/<时间>/`，保留 168 份。`split.sh install-data` 生成的 `run.sh` 多一个备份循环（每小时；只有 `/root/r2s-data/backup.env` 存在时才跑，地址端口写在里面、不入库），重跑时停掉旧 `run.sh` 的整个进程组（以前只杀外层循环，子进程占着端口）。恢复方法在 `SPLIT.md`。
  - 回合目录：`ops.sh deploy` 给 release 加 `eval_result` → `state/eval_result` 的链接，`publish` 允许 DEST 为 `eval_result[/...]`，`init` 的默认 `R2S_EVAL_ARGS` 指向状态目录。评测 Prompt 第 4 步、`scripts/datagen/SKILL.md`、`qc_publish.py`、`AGENTS.md` 改成 `r2s publish <运行目录>/eval_result eval_result`，`/root/RoboDojo/eval_result` 只是工作区。
  - `asset_client.py sync --if-new`：已是最新版本时，按本地 `.r2s_release.json` 补回被删掉的已入库文件和软链接（不下载清单、不动改过的文件）。
- **上线步骤**（数据库里 1640 个回合的编号是 `/root/RoboDojo/eval_result/...` 的绝对路径，换目录必须一起改写，否则质检结论会被标「缺失」、新回合没有结论）：`r2s deploy`；先在线 `rsync` 一遍 `/root/RoboDojo/eval_result/` → `state/eval_result/`；停 `r2s-platform`，再 `rsync` 一遍、备份数据库、把 episode 的 id 和 doc 里的路径前缀换掉、`platform.env` 的 `R2S_EVAL_ARGS` 改成 `--eval-root /data/r2s-platform/state/eval_result`，启动。`dsw-1`：`split.sh data`、写 `backup.env`、`split.sh install-data`。
- **验证**：本机 uv 临时环境 `pytest test_asset_store.py test_server.py test_split.py scripts/datagen` 92 passed、1 skipped（新：`--if-new` 补回删掉的文件、不动改过的）；ruff 0.11.7、`bash -n` 三个脚本、`git diff --check`。`state_backup.sh` 和迁移只能在服务器上验证，结果见下两条。
- **上线**（11-03 11:10，[PR #133](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/133) 合并 `40655f6`）：`r2s deploy 40655f6`（上一个 `a98a619`，另一会话刚上线的 #132）。`r2s` 跑的是旧 release 的 `ops.sh`，新 release 没建 `eval_result` 链接，手动补了（`chattr -i` 再 `+i`；以后的部署会自己建）。回合目录迁移：先在线 `rsync` 1.6 GB（5 s），停平台和资产定时器，再 `rsync --delete`，数据库备份 `state/backups/eval-root-move-20261103-111029.sqlite3`，1640 个 episode 的 id 和 doc 路径前缀换成 `/data/r2s-platform/state/eval_result/`，`platform.env` 备份 `.bak-evalroot-20261103-111029`，启动（停了约 8 s）。核对：迁移前后都是 1640 回合、2 个有人工结论、1 个本来就标缺失；经网关 `eval_roots` 是新目录，视频 206，旧路径 404；`r2s publish /nonexistent eval_result` 过了 DEST 检查。`/root/RoboDojo/eval_result` 原样留着（平台不再读），以后往里写的回合不会出现在网页上。
- **dsw-1**：`split.sh data 40655f6`，写 `/root/r2s-data/backup.env`（600），`split.sh install-data`：**数据服务中断约 1 分钟**——新的进程组停止循环里，前一组停掉后后面的 PID 已不在，`ps` 失败，`set -euo pipefail` 让脚本在启动新 `run.sh` 之前退出；手动 `setsid nohup run.sh` 恢复，已修（`|| continue`）。第一次备份：数据库那步成功，rsync 新开的 SSH 被 5090-2 入口重置（快速连续的新连接会被重置）→ 改成两步共用一条连接（ControlMaster），失败后 5 分钟重试（要重跑 `install-data` 才换上新循环，没重跑，旧循环失败后等 1 小时）；手动跑一次时链路掉到约 85 KB/s（5090-2 磁盘空闲、读的是页缓存，瓶颈是链路），全量约 3.4 GB → 加了 `flock`（同时只跑一份）、固定的 `.partial` 目录和 `rsync --partial`（失败后接着传）。

### 平台各处只显示已入库资产、5090-2 定时同步（2026-11-03 上午，`chongzheng/platform-asset-gate`）

- **用户问**：为什么网页还读 `5090-2`，不是只有备份进 DSW 的资产才显示吗？答：`5090-2` 的共享库是资产库的同步副本（仿真本来就要本地文件），网页按 `.r2s_release.json` 过滤；但核对上线代码发现过滤不全。用户选「在 5090-2 补齐过滤 + 定时同步」（另一方案是物体 / 布局目录直接由 `dsw-1` 提供，没选）。
- **改动**：`server.py` 的 `published()` 一律比对内容（哈希按路径 + 修改时间 + 大小缓存在进程里），目录（房间、材质）看资产库里有没有它下面的文件；`shown(assets)` 给各处用：布局计数（以前只看在不在清单、不比内容）、物体的 `description.json` 和库内渲染图（逐个）、`/api/clutter`、`/api/rsi-options` 和保存随机方案时的可选项（`rsi_profile.options` 加可选 `keep`，数据生成脚本不传、行为不变）、`/file` 下资产库里的文件（没入库 404）。物体编号占用照旧算本地的。`asset_client.py sync --if-new`：镜像已是最新版本时什么都不做；`ops.sh sync-assets` 改成同步写了新 `.r2s_release.json` 才重新扫描；`ops.sh install` 在有 `R2S_ASSET_URL` 时装 `r2s-platform-assets.{service,timer}`（开机 5 分钟后、之后每 10 分钟 `sync-assets --if-new`，日志 `state/asset-sync.log`）。`ASSET_STORE.md` 同步。
- **决定**：定时任务只拉新版本，不在同一版本内反复「修复」，免得每 10 分钟把有人正在 `5090-2` 上改的文件换掉；出新版本时和手动同步一样，被改过的已入库文件进 `.r2s_trash/`。
- **验证**：本机 uv 临时环境 `pytest test_asset_store.py test_server.py test_split.py scripts/datagen` 92 passed、1 skipped（新测试：干扰物、随机化可选项、目录、改过的布局、`/file` 404、`--if-new` 不动本地改动、出新版本时同步）；ruff 0.11.7 check / format、`bash -n ops.sh`、`git diff --check`。首次扫描要算的哈希在 `5090-2` 上约 760 MB（布局 18669 个 205 MB、物体图 1025 张 552 MB）。
- **上线**（11-03 10:33）：[PR #130](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/130) 合并 `13601f2`（CI 通过）；`r2s deploy 13601f2`（上一个 `69ee772`）；`r2s install` 装上 `r2s-platform-assets.timer`（主服务和隧道的 unit 逐字没变），首次运行 `mirror already at release 1`、没重新扫描。核对：过滤前后布局 18669 / 18669、随机化可选项各项数量相同、干扰物 96 类，扫描布局 1.4 s；经网关物体 2372、在库 2144、未入库 0，`asset_release` v1，库内渲染图 `/file` 200。回滚 `r2s rollback`；停定时器 `systemctl disable --now r2s-platform-assets.timer`。
- **剩余**：资产库新版本最多 10 分钟后才出现在网页上（要马上看就手动 `r2s sync-assets`）；`/file` 404 和改过的布局不计数只在单元测试里验证过，线上没造未入库文件去试（不动共享库）。

### 自助注册，系统管理员审核后才能登录（2026-11-03 上午，`chongzheng/user-register-approval`）

- **用户要求**：BanzhiFlywheel 加注册，填中文全名、对应的小写全拼（作为用户名）和自设密码，系统管理员审核后才能用。
- **做法**（只改网关侧：`core.py`、`gateway.py`、`index.html`）：`users` 表加 `approved`（旧库启动时补列，默认 1，原账号不受影响）。`POST /api/register` 不用登录：用户名 `^[a-z]{2,32}$`、姓名 2–32 个汉字（可含 `·`）、密码至少 8 位，重名 409，建的账号 `approved=0`。未审核账号登录回 403「待审核」，已有会话和 key 也不认。成员管理表格多一列状态（已通过 / 待审核）、「通过审核」按钮（`PUT /api/users {"approved": true}`）和待审核数；拒绝就直接删账号。登录页有「注册账号」入口。
- **上线**：11-03 11:05 第一次 `split.sh gateway 295513b`（未合并的分支）上线后，10 秒后别的会话部署 `a98a619`（PR #132）把它覆盖了，所以线上一度没有注册。改为 rebase 到 `origin/main` 后合并再部署。
- **验证**：uv 临时环境 `pytest test_server.py test_split.py` 23 passed（旧断言补 `approved` 字段），ruff 0.11.7 check / format、`git diff --check`；第一次上线时线上 `POST /api/register` 200。没有单测覆盖注册流程本身。

### 登记模型精简（2026-11-03 上午，`chongzheng/platform-model-register-slim`）

- **用户要求**：登记模型要填的太多；「名称」改「显示名称」，「编号」改「模型 ID」，「框架」不要，「说明」改「模型介绍」，第一个版本不放在登记模型里。
- **改动**（只改页面和报错文字，数据格式不变）：登记表单只剩显示名称、模型 ID、模型介绍，登记后打开模型详情，在那里点「发新版本」发 v1（v1 不要求「较上一版本的差异」，和之前一样）；模型列表去掉「框架」列，模型详情去掉框架字段，`FRAMEWORKS` 下拉删除。后端 `models.MODEL_FIELDS` 仍收 `framework`，老记录和评测申请里抄的 `reg.framework`（脚本专家基线靠 `scripted_demo` 识别）不受影响。
- **验证**：`uv run ... pytest src/real2sim_platform` 31 passed；`ruff check` 通过；页面脚本 `node --check`；本机临时平台（`/tmp/r2s-slim`）浏览器里登记模型 → 0 个版本、无 framework 字段 → 详情发 v1 成功。本机 `check.sh` 的 pytest 用到 conda Python 缺 `transforms3d`，没跑全量，交给 CI。
- **上线**：[PR #132](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/132) 合并 `a98a619`，11-03 11:1x 用户确认后已部署：`r2s deploy a98a619`（5090-2 后端）、`split.sh gateway a98a619`（网关）；线上页面已是新表单。回滚：`ssh 5090-2 r2s rollback`、`split.sh rollback gateway`。

### 线上基准补写泛化、平台外的训练数据（2026-11-02 晚，`chongzheng/platform-eval-external-data`）

- **用户要求**：接着上一节补全，并验证通过，需要时改测试基准等相关部分。
- **线上基准补写泛化**（管理员临时会话 `PUT`，按仓库和服务器上的生成脚本定档；L2 = 和训练同一个生成器、不同 seed，范围和训练一样）：
  - `block_pattern@v1` 空间 L2、场景 L1（0–2 块干扰积木），其余 L0；`block_sort@v1` 空间 L2、物体 L2（颜色 / 形状从训练的 5 类里抽）；`blocks@v1` 空间 L2（按上游任务范围，平台上没有对应训练数据）。
  - `pour_beans@v1`、`@v2` 空间 L2、场景 L1（2–5 个杂物），和训练 `g1d_shenzhen_pour_beans_cup_or_mug_500` 同一个生成器；v2 的说明写明豆子换成 11-01 标定的物理，和训练数据不同。
  - `pour_half@v1`、`@v2` 全 L0（孪生，训练是附近抖动的 L1）；v2 说明写明满杯、新豆子，训练是半杯旧豆子。
  - `pour_mcups_eps380@v1` 空间 L0、场景 L3（办公室条目只换房间）；说明写明办公室条目的 env 配置 `g1d_beans_eps380` 还在 PR #112、两个条目的布局只在 `5090-6` 的运行目录。
  - 线上再改已启用基准的泛化返回 409（核对过）。
- **基准**：`pour_half@v1` 改成弃用（布局只在 5090-4，已被 v2 取代）。`pour_beans@v1/v2` 的布局不在共享库，在 `5090-2:/data/robodojo-runs/sz-cupmug-eval-20261022/` 里，条目备注原本就写了，没动共享库。
- **数据集**：线上模型版本登记的训练数据大多是单份采集数据，而线上只有 4 份的 `beans@v1` 和 10 份的 `blocks@v1`（都是草稿），补了两个草稿：`sz_cup_or_mug_beans@v1`（`g1d_shenzhen_pour_beans_cup_or_mug_500`）、`office_random_hand_beans@v1`（`g1d_office_pour_beans_random_hand_yaw_100`）。
- **代码**：
  - 提交评测的数据集下拉加「平台外的数据（真机、OSS 上的数据等）」，选了要写明在哪、什么格式，存为 `reg.train_external`；服务器要求新评测（脚本专家除外）有 `train_dataset` 或非空的 `train_external`，两个都给 400。Prompt、评测抽屉、列表按平台外数据显示。给真机数据（`wanvlmmask-pourbeans-eps380`）或 OSS 数据（`ewam-2krobot15w-pourbeans520v3`）训练的模型用。
  - 自动选数据集：版本登记的 `train_data` 里有数据集编号就选它，否则选含这份采集数据、份数最少的数据集，都没有就选「平台外的数据」并把登记的文字预填进去；换版本时重新选（原来只在换模型时选）。
  - `scripts/datagen/SKILL.md` 评测申请一条补了这两点。
  - 提交向导和模型详情的「用 vN 提交评测」不再列从评测导入的版本（`imported_from`）：服务器本来就 409「只对应那一条」，线上 `openwam-sz-beans`、`pi05-sz-beans`、`ewam-*-sz-beans` 的版本都是导入的，要再评测先发新版本（`chongzheng/platform-eval-hide-imported`）。
  - 线上核对 Prompt 时发现泛化每行写的是档位的默认范围（如 `pour_beans@v2` 写成有底座、桌高抖动，`pour_mcups` 的 L3 写成 6–10 个干扰物），和基准实际不符；Prompt 和基准详情改成只写档位名（「L2 训练范围全开」），具体范围以说明为准，默认范围只留在新建表单的提示里。第 3 步「颗粒任务用 g1d_beans_collect」和条目的 env 配置冲突，改成按条目的 env 配置跑、不要换（`chongzheng/platform-eval-gen-text`）。
- **上线**：PR #125（`c8dcac6`）、#126（`6b3a6f4`）、#127（`69ee772`）依次合并、CI 通过，各自 `r2s deploy` + `split.sh gateway`，现在两端都是 `69ee772`（上一个 `6b3a6f4`）。回滚 `ssh 5090-2 r2s rollback`、`split.sh rollback gateway`。在 zsh 里 `git push 5090-2:/root/RoboDojo $S:refs/heads/incoming-main` 会被 `:r` 修饰符吃掉，sha 要写字面值或 `${S}`。
- **线上端到端验证**（管理员临时会话，结束后已关闭）：
  - 提交了两条评测：`wanvlmmask-pourbeans-eps380` v1 + 平台外数据 + `pour_mcups_eps380@v1`；一个临时模型（权重同一 OSS 目录）+ `sz_cup_or_mug_beans@v1` + `pour_beans@v2`。`request.json` 带权重、平台外数据 / 数据集快照（500 回合、location）、基准条目和泛化；不带训练数据 400。线上页面生成的两份 Prompt 逐段核对过（第 0 步、OSS 换算、训练数据、条目、泛化、步骤）。
  - 在本机按 Prompt 第 0 步实跑：`ssh 5090-2` 看到 8 张卡（0、2、3 空着），`/data` 只剩 52G（98%）；`ssh dsw-share1 ls` 看到 WanVlmMask 权重 17 GB；从 dsw-share1 经本机 `tar | ssh` 中转一个小文件到 5090-2 的临时目录，sha256 两端一致，临时目录已删。
  - 测试评测、临时模型和它们在 `5090-2:/data/r2s-platform/state/real2sim/evals/` 的目录都已删；线上列表里没有残留。
- **验证（代码）**：`bash scripts/check.sh origin/main` 198 passed、5 skipped（`test_http` 加了平台外数据的空串 / 和数据集同时给 400、正常写进 `request.json`）；页面脚本 `node --check`；本机临时平台浏览器里：版本登记真机数据时自动选「平台外的数据」并预填，提交后 Prompt 训练数据写「平台外的数据：…」；版本登记 `g1d_shenzhen_pour_beans_cup_or_mug_500` 时选了 1 份的数据集而不是 4 份的 `beans@v1`，来回换版本会重新选。

- **没做 / 风险**：
  - `5090-2:/data` 98%，放一个 17 GB 的权重就快满了；Prompt 第 0 步会让 agent 看 `df`，但真要跑大模型前得先清理。
  - 线上 Shenzhen 倒豆的模型版本（`openwam-sz-beans`、`pi05-sz-beans`、`ewam-*-sz-beans`）全是从评测导入的，要再评测得先发新版本（向导里现在看不到它们）。
  - `pour_mcups_eps380@v1` 的布局只在 `5090-6`，办公室条目的 env 配置还在 PR #112；`pour_beans@v1/v2` 的布局在 `5090-2` 运行目录、不在共享库（装共享库要用户批准）。

### 模型评测：选数据集和测试基准，泛化随基准，测试 Prompt 自己运行（2026-11-02 晚，`chongzheng/platform-eval-benchmark-prompt`）

- **用户要求**：「评测 · 模型评测」不够方便。训练数据从数据集里选；接口和环境不用再填（数据集定了）；不能按单一任务评测，只能选测试基准；基准自带泛化说明，创建基准时就定，评测时不另选；取消分派，生成测试 Prompt 让提交人自己运行，并要确保他的电脑能连上 `5090-2` 和 `dsw-share1`（传模型数据、操作仿真）。
- **后端**（`benchmarks.py`、`server.py`）：
  - 基准加 `generalization`：`spatial / scene / object / camera / language` 各 0–3 的整数，加必填的 `notes`（`generalization_error`）。新建基准必须带；草稿可以改；启用或弃用的版本不能改（409），但之前没写过的老版本允许补写一次。默认基准 `pour_beans@v1`（空间 L1）、`blocks@v1`（空间 L1）带上了，但只对新库生效，线上已有的基准都还没有。
  - 新评测必须带 `reg.benchmark`（400「评测只能选一个测试基准」）；非脚本专家的新评测必须带 `reg.train_dataset`（`simdataset` 的编号）。服务器把基准的 `benchmark_generalization`（和原来的 `benchmark_jobs` 一样）和数据集当时的组成 `train_dataset_parts`（每份采集数据的 name、task、env_cfg、episodes、location，取自 `registry.json`）抄进申请，`train_data` 写成「名称（编号）」。数据集不变时之后的更新沿用原来的快照，之后改数据集组成不影响已提交的评测。老评测（按任务、带接口和负责人）照样能看、能改。
- **页面**（`index.html`）：
  - 提交评测向导从三步改成两步。第一步「模型与训练数据」：模型、版本、数据集下拉（版本登记的 `train_data` 里含数据集编号时自动选上），下面显示数据集的任务、env 配置、回合数；去掉了「接口与环境」整组。第二步「测试基准」：基准下拉（必选），下面显示条目和泛化，加重复次数、脚本专家对照、备注；去掉了任务、场景、泛化等级、布局数和「分派」整步（截止、优先级、负责人）。
  - 评测抽屉顶部是「测试 Prompt（提交人自己运行）」。第 0 步先 `ssh 5090-2`（看空卡和 `/data`）和 `ssh dsw-share1`（`ls` 权重在 ossfs 挂载上的路径，由 `oss://ai-yw2030-oss/2030-EAI/…` 换算成 `/mnt/data/…`），任何一台连不上就停下；两台之间经本机中转模型数据。之后依次是训练数据（各份采集数据，接口按 LeRobot `meta/info.json` 和 CONTRACT 对齐）、基准条目和泛化（布局已按泛化生成，不另加随机）、步骤（每卡最多 4 个仿真进程；状态由提交人在「进度」里改，或用自己的读写 key `PUT`）。「受理」改名「进度」，去掉负责人；列表的「评测负责人」列换成「测试基准」「训练数据」；状态 `submitted` 显示「待运行」。
  - 新建基准表单加「泛化」：五个维度的档位下拉（下面显示该档的默认范围），选级别 L0 / G1 / G2 / G3 时五个维度一起填成对应档，D 手动设；泛化说明必填。基准详情加「泛化」一节；没有泛化的老版本，管理员可以补写一次（按级别预填）。基准列表的级别下面显示泛化摘要。
  - `scripts/datagen/SKILL.md` 评测申请两条按新流程改了。
- **验证**：`bash scripts/check.sh origin/main`（uv 临时环境、ruff 0.11.7）198 passed、5 skipped；`test_http`、`test_benchmarks`、`test_models` 加了：没有基准 / 没有数据集 / 数据集不存在 400，`request.json` 带泛化和数据集快照，改数据集组成后快照不变，基准泛化的各种非法值、草稿可改、启用后 409、老版本补写一次。本机临时平台（新库 + 仓库现有 23 个评测）浏览器里走了：提交向导两步（数据集按版本自动选上，基准卡片显示条目和泛化，没选基准时报错），提交后抽屉里的 Prompt 内容（上面第 0 步、OSS 路径换算、4 份采集数据、泛化 5 行）；老基准补写泛化后只读、再改 409；新建基准选 G2 五个维度都变 L2、没写说明时报错、写了后保存为草稿。测试中写进 worktree 的 `real2sim/evals/openwam-sz-v1-20261102/` 已删。
- **上线**（用户 11-02 21:53 同意）：PR #123 合并 `319da6e`（CI 通过）；`r2s deploy 319da6e`（上一个 `120853b`），`split.sh gateway 319da6e`（上一个 `120853b`）。核对：`r2s-platform`、隧道 active，后端 current 指向 `319da6e`；公网首页 200 且含新代码，未登录 `/api/me` 401。回滚 `ssh 5090-2 r2s rollback`、`split.sh rollback gateway`。
- **没做 / 下一步**：
  - 线上基准的泛化已补写（见上一节）。
  - 提交人的电脑要有 `5090-2` 和 `dsw-share1` 的 SSH 配置（Prompt 里只写名字，地址、端口、密钥向管理员要）；`dsw-share1` 不在 `AGENTS.md` 的服务器清单里。

### 长期资产库（dsw-1）、提交审核、5090-2 同步、操作记录（2026-11-02 晚，`chongzheng/platform-asset-store-dsw`）

- **用户要求**：`5090-2` 是开发仿真机器、经常变动，容易弄坏物体资产；长期存储放 DSW 的 NAS / OSS，新物体必须提交到那边的资产库才在网页上显示，提交要用 API key。另外记录每一次网页操作和 key 操作。用户选定：NAS 放正本、每次入库备份 OSS；范围是整个 `Assets/`（加 `sources/`，绝对软链接指向它）；提交后待审核，仿真平台管理员在网页通过才入库；`5090-2` 起初选只读镜像，看完方案后改成不做只读挂载、保持可写，用一个同步命令；记录全部网页修改和每个 key 请求（含只读），系统管理员可查、可导出 CSV。
- **做了什么**（设计见 `src/real2sim_platform/ASSET_STORE.md`，操作记录见 `SPLIT.md`「操作记录」）：
  - `asset_store.py`：按 SHA-256 存文件、每个版本一份完整清单、版本日志；提交（tar 流、路径清洗、软链接原样、错误 / 警告检查）、审核（通过时重查）、命令行导入 / 删除 / 备份到 OSS。由 `data_service.py`（`--assets-root`、`--assets-archive`）提供 `/api/assets/*`，网关转发到 `dsw-1`。命令行和服务同时发布时，版本文件用 `os.link` 排他落盘，后到的报错。
  - `asset_client.py`：`submit`（读写 key）、`sync`（按大小和修改时间增量、`--verify` 全部重算、下载校验哈希；被替换的本地文件挪 `.r2s_trash/`，资产库没有的文件默认不动、`--prune` 才挪；成功后写 `Assets/.r2s_release.json`）、`status`。`5090-2` 上包成 `r2s sync-assets`（`ops.sh`，读 `platform.env` 的 `R2S_ASSET_URL` 和 `/data/r2s-platform/asset-sync.key`，同步完重新扫描）。
  - `server.py`：有 `.r2s_release.json` 时只显示其中的物体（`metadata.json` 哈希要对上）和布局，其余标「未入库」；`/api/info` 带同步到的版本。没有这个文件时行为不变。
  - 网关：`state/audit.sqlite3` 记录（密码类字段打码，365 天），`GET /api/audit` 只给系统管理员、key 不能查。
  - 页面：「资产」下新增「资产入库」（资产库和 `5090-2` 同步状态、待审核、怎么提交、已处理、版本记录）；「成员管理」底部「操作记录」（筛选、加载更多、导出 CSV）。
  - `split.sh install-data` 生成的 `run.sh` 带资产库参数；README、`scripts/objects/SKILL.md`、`AGENTS.md`、`CLAUDE.md` 的共享库流程改成提交、审核、`r2s sync-assets`，资产库上线前仍按旧五步。
- **验证**：`bash scripts/check.sh`；`test_asset_store.py`（资产库提交 / 审核 / 删除 / 并发发布 / 备份；网关 + 数据后端端到端：权限、key 提交带软链接、网页审核、同步（默认不动多余文件、`--prune`、被改坏的文件换回且原件进 trash、`--verify`）、操作记录和 CSV；平台只显示已入库）。本机起网关 + 数据后端 + 仿真后端，浏览器里用 key 提交、展开详情、通过发布 v1、看操作记录（6 条：两次登录、建 key、key 提交、无效 key 401、审核通过，密码打码）、导出 CSV，再 `sync` 本机副本到 v1、`/api/info` 读到版本（这一步是改成可写同步之前做的，之后只跑了单元测试）。`ops.sh sync-assets` 只过了 `bash -n`。没上服务器。
- **上线**（用户 11-02 21:13 同意）：PR #121 合并 `120853b`；`split.sh gateway 120853b`（上一个 `72ca8d2`，`state/audit.sqlite3` 已建）；`split.sh data 120853b`，然后停掉 `dsw-1` 旧的 `run.sh` 和它的两个子进程（`install-data` 只杀外层循环，子进程会占着端口）再 `split.sh install-data`，服务带上 `--assets-root /mnt/workspace/r2s-assets --assets-archive /mnt/data/r2s-assets`，两条隧道 up；`r2s deploy 120853b`（上一个 `9433a42`）。
- **导入前预检**（在 `5090-2` 上用 `asset_store.py` 的规则遍历，不传数据）：102576 个文件、5347 个软链接、112 GiB，路径和链接都合规；3 个 JSON 错误都在 `sources/agibot/`（`geniesim-lfs.json`、一件碗的 `.vscode/{launch,extensions}.json`），是第三方包原样文件。改成 `sources/` 下的坏 JSON 只给警告、`Assets/` 下仍拒收；另修了 `Geometry/photo/map.json` 这类文件被当成物体目录的误报（`chongzheng/platform-asset-store-import`）。`dsw-1` 直连 `5090-2`（`root@116.63.180.90:34142`，`dsw-1` 自己的密钥）实测单连接约 40 MB/s（有时会掉到几十 KB/s）。
- **导入和同步**：PR #122 合并 `c3b433e`、`split.sh data c3b433e`。`dsw-1` 上 `/root/r2s-data/import.sh`（直连 `5090-2` 打包，`nice` + `ionice`）11-02 21:22–23:46 导入，资产库 v1：102576 个文件、5347 个软链接、120.3 GB，和预检一致，50 条警告（官方 `simready_*` 没有 USD 等），日志 `state/asset-import.log`。平均约 0.9 GiB/分钟，中间有几段停在原地十几分钟又恢复。建了一把只读 key「5090-2 资产同步」（管理员账号，365 天，经网关建、有操作记录）放 `5090-2:/data/r2s-platform/asset-sync.key`（600），`platform.env` 加 `R2S_ASSET_URL`（备份 `platform.env.bak-assets-*`）。`r2s sync-assets --dry-run`（2 分 40 秒，全量重算哈希）0 个要下载、0 个链接要改、0 个多余文件，然后正式同步：写 `Assets/.r2s_release.json`（18.5 MB）和 `.r2s_hashes.json`，重新扫描。核对：网关 `/api/info` 的 `asset_release` 是 v1，物体 2372 件中在库 2144、未入库 0。OSS 备份 `asset_store.py --archive /mnt/data/r2s-assets` 11-02 23:5x 起在 `dsw-1` 后台跑（日志 `state/asset-archive.log`，结束才打印），页面「OSS 备份」完成前显示「还没有」。
- **下一步**：OSS 备份跑完后在页面确认显示 v1；只读 key 2027-11-03 过期，到期前换；定时同步见上一节；`split.sh install-data` 只杀 `run.sh` 外层循环，重跑前要先停掉旧的 `data_service.py` 和隧道子进程（这次是手动停的，脚本没改）。
- **风险**：`5090-2` 共享库仍可写，直接改动不会显示在平台上（`metadata.json` 哈希对不上即「未入库」），但运行时照样读到，评测可能用到被改过的资产，直到下次同步换回；大批量提交经阿里云出口很慢，只适合单个物体。

### 测试基准列表每个基准一行（2026-11-02 晚，`chongzheng/platform-bench-group`）

- **用户要求**：列表里「倒豆 `pour_beans@v1` / `@v2`」「倒半杯 v1 / v2」同名分两行，看着像两个基准，改成一个基准一行。
- **改动**（只改 `index.html` 的 `viewBenchmarks`）：按 slug 分组，每组显示最新的已启用版本，没有就显示最新版本（草稿不顶掉已启用版本）；版本列多于一版时加「共 N 版」，其他列（状态、任务条目、上榜模型、最好成绩）都是这一版的；打开任一版本时那一行都高亮。旧版本从详情底部「版本」切换。版本记录本身、提交评测的基准下拉（仍列出所有已启用版本）没改。
- **验证**：`bash scripts/check.sh origin/main`（uv 临时环境、ruff 0.11.7）195 passed、5 skipped；`node --check` 页面脚本。本机临时平台（默认基准 + `pour_beans` 复制出 v2 启用、v3 草稿）：列表两行「积木 v1」「倒豆 v2 · 共 3 版」，详情版本 chips v3 草稿 / v2 / v1，切到 v1 后列表那行仍高亮。截图工具超时，只用页面脚本读了表格和详情。
- **上线**：[PR #117](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/117) 合并 `72ca8d2`，11-02 20:4x `split.sh gateway 72ca8d2`（上一个 `4f05018`，只差本改动）；仿真后端不用动（`index.html` 只由网关提供）。核对：`r2s-gateway` active、current 指向 `72ca8d2`、未登录 `/api/me` 401、网关返回的页面含新代码。回滚 `split.sh rollback gateway`。

### 每件物体都能隐藏（2026-11-02，`chongzheng/platform-hide-any-object`）

- **用户要求**：所有物体都加隐藏按钮。之前只有已建模（有生成脚本或已装库）的物体在详情里有「隐藏」，其余只有「删除物体」。
- **改动**（只改 `index.html`；服务端本来就允许仿真平台管理员隐藏任何物体）：详情右上对所有未隐藏的物体都给「隐藏」，能删或被任务占用的物体旁边仍是「删除物体」。`objDeleteBlocker` 数变体时也算隐藏的变体，和服务端 `object_delete_blocker` 一致（否则隐藏了变体后本体显示可删、点了 409）。
- **验证**：`node --check` 页面脚本；本机临时平台（空库扫描出 160 件物体）浏览器里：已建模物体只有「隐藏」，被任务占用的五粮液有「隐藏」「删除物体」；点隐藏后列表 160 → 159、服务端 `hidden: true`、筛选栏出现「已隐藏 1」，取消隐藏后恢复。本地数据里没有可直接删除的物体，那一支没在页面上点。上线：[PR #116](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/116) 合并 `7d6c74c`，`split.sh gateway 7d6c74c`。
- **变体跟着本体隐藏**（`chongzheng/platform-hide-with-variants`）：用户发现隐藏了的物体还在显示。线上 3 件（`Garment/long_zip_bag/00000`、`Rigid/bottle_cap/00000`、`00001`）只隐藏了本体，变体没隐藏；物体页把变体归到本体卡片（`cardDocs`），有可见变体时本体卡片照样出现。改成 `hideObject` 隐藏本体时连同变体一起隐藏，恢复变体时本体一起恢复（恢复本体时变体也恢复），确认框和提示写明连带几件。验证：本机临时平台造两个假变体（`preview/check.json` 写 `variant_of`，测完删了）：隐藏本体 162 → 159、卡片消失；单独恢复一个变体时本体跟着恢复、另一个变体仍隐藏；恢复本体全部回来。上线：[PR #118](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/118) 合并 `4f05018`，`split.sh gateway 4f05018`（上一个 `7d6c74c`）。随后用管理员临时会话在线上对已隐藏、但还有可见变体的 20 件本体重跑一次隐藏，98 件变体跟着隐藏（记录署名「管理员」），之后没有这种本体，隐藏总数 130。

### 物体资产页卡在「加载中」（2026-11-02，`chongzheng/platform-objects-null-gen`）

- **现象**：线上点「物体资产」页面不变，一直「加载中…」。原因：`Garment/microfiber_towel/00001`（11-02 agent 代登记）的 `gen` 是 `null`，`runtimeText(g = {})` 的默认值只管 `undefined`，读 `null.rt_color` 抛异常，整页渲染中断。
- **修**：`runtimeText` 用 `g?.`，`null` 和缺省一样处理。数据没改。
- **验证**：`node --check` 页面脚本；线上浏览器（管理员临时会话）修复前直接调 `VIEWS.objects()` 复现报错，修复后物体页 2063 件正常显示。
- **上线**：[PR #108](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/108)；11-02 19:4x `split.sh gateway a38e1ac`（上一个 `68063e4`，只差这一行）。19:34 PR #109 会话用 `85e8865`（不含修复）重新部署网关，问题复现；于是把修复合进 `main` 再从 `main` 部署网关（见下一行）。仿真后端不用动（`index.html` 只由网关提供）。

### 已有评测归到模型、成功率折线图（2026-11-02 晚，`chongzheng/platform-model-charts`）

- **用户要求**：线上已有的评测能整理的整理成模型和版本；能看同一个模型不同版本的成功率折线图（比如按时间），同一个测试基准不同模型的对比折线图。
- **后端**：版本加可选短名 `label`（≤ 40 字，图表横轴和版本下拉用）。管理员可从已有评测导入版本：`POST /api/model-version` 带 `imported_from: <评测编号>`，权重必须等于那条评测的 `checkpoint`（不查 OSS，老评测是服务器路径），一条评测只能导入一次（409）；之后评测 PUT `reg: {model, model_version}` 指向这个版本时，服务器只在原 `reg` 上加这两项、不抄版本内容，`request.json` 其他字段不变；别的评测不能指向这个导入版本（409）。管理员可以改模型登记人 `owner`（必须是已有账号），新建时也可直接指定。新发的版本仍然只收 OSS。测试在 `test_models`。
- **页面**：纯 SVG 折线图（无外部库），点圆点打开那条评测，悬停显示版本、成功率、回合数、95% 区间、评测编号和时间。模型抽屉顶部「成功率」：横轴「按版本 / 按评测时间」，每个任务 × env 配置一条线，多于一条时加粗的「全部回合加权」，竖条是 95% 区间，虚线是脚本专家成绩（`expert_success_rate`）；按版本时每个版本取最近一次评测，已取消的评测不画。测试基准抽屉顶部「模型对比」：指标「加权 / macro」，横轴「按评测时间 / 按版本序号」，每个模型一条线，脚本专家基线是虚线，没登记模型的评测各自一个点。版本卡片显示短名和「从评测导入」标记。修了 `benchScore` 两处匹配：老 `result.json` 的 seed 字段叫 `layout_seed`，之前当成没有，深圳的 13 条评测也算进了 `pour_beans@v2`（seed 901）；脚本专家跑的积木任务 `env_cfg` 为空，之前连提交时选了的基准也匹配不上，榜单空着。
- **归并**（导入脚本在本机 `.agent/import_models_20261102.py`，不入库；走 API，可重复跑）：`openwam-office-mcups` v1–v4（step1000、step1000 平滑、step2500 平滑、step3000 平滑），`openwam-sz-beans` v1–v6（step1000、2000、3000、3000 夹爪 0.96、2000 夹爪 0.96、2000 滞回夹爪），`ewam-2krobot15w-sz-beans`、`ewam-3khuman6w-sz-beans` 各 v1 step5000、v2 step20000，`pi05-sz-beans` v1 step9999、v2 step9999 夹爪 0.96（那次评测已取消）、v3 step19999，`ewam-5000g1-15w`、`ewam-5000g1hv-15w` 各 v1。版本按训练 / 改动的先后排，差异是我按原评测的「版本」说明写的。登记人都是 chongzheng（原提交人）。4 条脚本专家基线不挂模型，作为图里的参照线。
- **验证**：`bash scripts/check.sh origin/main` 195 passed、5 skipped。本机临时平台（仓库现有 23 个评测拷到临时目录 + 线上评测、基准记录）跑导入脚本两遍（第二遍无改动），核对 19 份 `request.json` 只多了 `model`、`model_version`；浏览器看了模型列表、`openwam-sz-beans` 两种横轴和悬停、`pour_beans@v1` 两种横轴、`pour_half@v2`（两个预训练底座 + 脚本专家虚线）。
- **上线**：[PR #109](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/109) 合并 `85e8865`，11-02 晚 `r2s deploy 85e8865`（上一个 `68063e4`）+ `split.sh gateway 85e8865`；随后用管理员临时会话经网关跑导入脚本（用完关掉会话）。核对：7 个模型登记人都是 chongzheng，版本数 4 / 6 / 2 / 2 / 3 / 1 / 1，23 条评测里 19 条挂上模型，`openwam-sz-beans-step2000-hyst` 的 `checkpoint`、`version` 说明保持原样；未登录 401。
- **下一步可做**：新评测按模型版本提交后，图里会自动接上；要在图上区分「换权重」和「只改推理设置」，可以给版本加一个类别字段（现在靠短名）。

### 评测板块加「模型管理」（2026-11-02，`chongzheng/platform-model-registry`）

- **用户要求**：评测要有模型管理：新模型评测时要登记模型，每个模型下有版本更新，每个版本填较上一版本的差异、推理代码、权重路径；`5090-2` 资源有限，权重只收 PAI OSS 路径。
- **后端**：`models.py`（新）：记录 kind `model`，编号小写字母开头（字母、数字、`-`、`_`），模型本身只有名称、框架、说明，`owner` 是登记人。`versions` 只追加：`POST /api/model-version` 加 `version = n + 1`（差异 `changes` 除 v1 外必填、`code` 必填、`weights` 必须是 `oss://<bucket>/<路径>`，可选 `train_data`、`notes`；服务器记 `by`、`at`），PUT 不收 `versions`，版本发出后不能改（写错就再发一版）。填 DSW 的 `/mnt/data/...` 会被拒，报错里给出对应的 `oss://ai-yw2030-oss/2030-EAI/...`。改模型、发版本、删模型只限仿真平台管理员或登记人；有评测引用的模型不能删（409）。`server.py` 评测 PUT：新评测（脚本专家基线 `framework: scripted_demo` 除外）必须带 `reg.model` + `reg.model_version` 且版本存在，服务器把这个版本的 `model_name`、`framework`、`version`（`v<n>`）、`changes`、`code`、`checkpoint`（OSS 路径）抄进 `reg`，所以 `request.json` 和给 agent 的任务文本字段名不变。老评测不受影响。测试 `test_models`，`test_http`、`test_benchmarks` 改成先登记模型。
- **页面**：「评测」第三排：模型管理 · 模型评测 · 测试基准。模型列表（最新版本及其差异、版本数、评测数、登记人）；「登记模型」和 v1 一起填；模型抽屉按版本从新到旧列差异、推理代码、权重（可复制）、训练数据、用这个版本的评测和成功率，「发新版本」（推理代码、训练数据预填上一版，权重要重填）、「用 vN 提交评测」。提交评测第一步改成选模型、版本（下拉新版本在上），下面显示这个版本的差异、代码、权重，评测编号 `<模型>-v<n>-<日期>`；训练数据默认取版本的。评测抽屉「申请内容」链到模型版本。权重是 OSS 时，给 agent 的步骤 1 改成：`5090-2` 没有 OSS 工具和凭据（11-02 `ssh 5090-2` 核实：没有 `ossutil`、`~/.ossutilconfig`），在 DSW 上从 ossfs 挂载读、经本机中转只拷进本次运行目录，核对大小或 sha256，评测结束（含失败）删掉。`scripts/datagen/SKILL.md`「评估外部训练的 checkpoint」同步写了这些。
- **验证**：`bash scripts/check.sh origin/main`（uv 临时环境、ruff 0.11.7）172 passed、5 skipped；`node --check` 页面脚本。本机临时平台（空库 + 仓库现有 23 个评测）浏览器里走了一遍：登记模型时填 `/mnt/data/...` 被拦并给出 OSS 路径，改 OSS 后登记 v1；发 v2 不写差异被拦，写了后成功；模型抽屉两版从新到旧；从抽屉「用 v2 提交评测」选测试基准 `pour_beans@v1` 提交，`request.json` 里 `model_version: 2`、`changes`、`code`、`checkpoint` 是 v2 的；评测存在时删模型 409，删评测后可删。测试记录已删除，没留文件。版本下拉起初 v1 在上（整数键对象按升序），已改。
- **上线**：[PR #106](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/106) 合并 `68063e4`，11-02 17:3x `r2s deploy 68063e4`（上一个 `3d150d8`）+ `split.sh gateway 68063e4`。核对：`split.sh status` 两条隧道和服务都在，公网首页 200 且有「模型管理」，管理员临时会话经网关 `GET /api/items?kind=model` 返回 `[]`，未登录 401。
- **限制**：版本不能改也不能删，路径写错只能发新版本说明。已有评测的归并见上一节。

### 积木数据集扩充：6 个原子任务 + 照图搭积木第 2 轮（2026-11-02，`chongzheng/task-blocks-atomic`）

- **用户要求**：「积木」数据集（`blocks@v1`，草稿）加原子操作任务，并扩充照图搭积木。用户选：6 个原子任务全做（放到标记、叠一块、按指令拿起、放进托盘、转向对齐、排成一排）；照图搭积木加造型（3 → 10）、彩色积木、干扰积木、更大的造型（6–8 块）；每个新任务和扩充后的搭积木各采 100 条合格回合，都进「积木」数据集。
- **照图搭积木**：`block_patterns.py` 加 7 个造型（彩色塔、L 形、小汽车、台阶、金字塔、大房子、城墙；索引 3–9，前 3 个不变，v1 基准和第 1 轮布局照旧），每块带漆色（`paints`）；判据允许同形状同颜色的积木互换位置（`pattern_match.pattern_error(groups=...)`，`block_patterns.groups`）；步数上限 `block_patterns.step_lim`（≤ 5 块仍 2700，每多一块 +600）；布局多放最多 2 块干扰积木（`distractor_<j>`，形状颜色和造型里的都不同）；图案卡按漆色画（卡片 3–9 新增）。采集插件验收 `pattern_built_v2`（同 v1 加互换）。
- **原子任务**：规则 `scripts/objects/block_atomic.py`（布局、颜色、站位，纯标准库），判据 `env/reward_manager/block_checks.py`（`is_block_placed_on` / `stacked_on` / `lifted` / `yaw_aligned` / `blocks_in_row` / `near`），任务 `task/RoboDojo/tasks/g1d_{place_block_on_mark,stack_block_on_block,pick_named_block,put_block_in_tray,rotate_block_parallel,line_up_blocks}.py`（公共类在 `g1d_place_block_on_mark.py`），脚本专家在 `scripted_demo.py`，采集插件共用 `scripts/datagen/plugins/_block_atomic.py`（验收 `block_atomic_v1`，比任务判据更严，连续 30 帧）。指令每回合按积木颜色和形状生成（都用第 5 个模板，同分拣）。新资产圆形标记 `Rigid/block_mark/00000`（`make_block_mark.py`，70 mm 方卡印 50 mm 红点）。
- **专家验证**（seed 950）：6 个原子任务各 10/10；照图搭积木 20 个布局（10 个造型各 2 个）20/20；v1 基准 seed 900 布局 0–2 用新代码 3/3。转向对齐起初 8/10：录下的位姿显示木板放下时偏差 < 1°，是松手后手退开时指尖（只张到抓取宽度）把它带转了 6–17°；`place_turned` 改成完全张开再退（`TURNED_RELEASE`），并按积木在手里的实际偏转修正最终手角，修后 10/10 过采集验收（最大 3.4°），排成一排不受影响。
- **采集**（5090-6 `/data/robodojo-runs/blocks-expand-20261102-114417`，代码 `dd43de7`；转向对齐在它的副本 `…-rot`，代码 `8e3fd59`）：候选 seed 660（搭积木第 2 轮）、670 / 680 / 690 / 700 / 710 / 720（6 个原子任务，顺序同上）各 150 个（split=train），分片为候选 +1..+3，每轮一张卡 3 个分片。6 个原子任务都是 103 条以上合格（拿起 104 次 103 合格、转向对齐 105 次 103 合格，其余全部合格），导出 `g1d_office_<任务>_100`（帧数见 `registry.json`），`audit.py` 100/100，开环回放各 3 回合全部重新合格（手臂 ≤ 3.4e-5 rad）。照图搭积木第 2 轮 107 次 103 合格（2 个牌坊碰倒一块，2 个小汽车一块朝向差 10°+），导出 `g1d_office_build_block_pattern_r2_100`（147423 帧，10 个造型各 8–12 条，干扰积木 0 / 1 / 2 块 32 / 43 / 25 条），审计、回放同样通过。7 份都登记了 `registry.json`（`incomplete`：没上传）、发布进数据质检（平台回合 907 → 1607）。
- **平台**：6 个原子任务按代码登记并锁定（第一次把物体角色写进了 `objects`，成了物体提示，解锁改到 `roles` 再锁定），各传了四视角示例视频；`g1d_build_block_pattern` 定义解锁改成 10 个造型 / 彩色 / 干扰积木 / 可互换后重新锁定（重试脚本把「解锁、改、锁定」重复了 4 遍，锁定历史里多 3 对无改动的解锁 / 锁定），加了城墙造型的示例视频；7 个采集轮次（`<任务>-r1`、`g1d_build_block_pattern-r2`）都「已完成」。11-02 16:5x `r2s deploy 3d150d8`（上一个 `4a5d715`，其间平台代码没改，网关不用动）后，「积木」数据集 `blocks@v1`（草稿）的组成加了 6 个原子任务（共 9 份）；第 2 轮的条目在 `chongzheng/task-blocks-pattern-r2`，合并部署后加入。
- **共享库**（5090-2）：新增 `block_mark/00000` 和 `block_pattern_card/00003–00009`（32 个文件，`--ignore-existing`，属主 1008，清单 `/data/robodojo-assets/backups/blocks-atomic-install-*.added.txt`），`r2s scan` 过。采集布局（seed 660–723、950）没装库，只在 5090-6 运行目录。
- **服务器事故**：5090-6 12:30 起约 1.5 小时 sshd 握手即断，之后自己恢复。期间在 5090-4 起了运行目录 `/data/robodojo-runs/blocks-atomic-20261102-123508`，采到约 280 条时 5090-4 的 `/data`（2 TB，主要是其他人的目录）写满，三轮采集退出；已停掉我在 5090-4 的进程、删掉那 10 GB 输出（剩 14 GB），全部改在 5090-6 重采。那段时间本机到服务器很慢（`git archive` 388 MB 传不动，改用 `ce0b87a..dd43de7` 的补丁在 5090-4 本地打）。编辑器在 14:54 把 4 个文件的旧缓冲写回过工作区（早期草稿：未格式化、`from block_patterns import`），已 `git checkout` 恢复。
- **验证**：本机 `bash scripts/check.sh origin/main`（uv 临时环境、ruff 0.11.7）193 passed、5 skipped（含新的 `test_block_atomic.py`、`test_block_patterns.py` 的互换测试）；GPU 上的见上。采集用的是合并 `main` 的 `sim-throughput`（每卡 4 进程、只渲染 3 路相机）之前的代码：HDF5 里本来就只录 `cam_head` 和两个腕部相机，和新代码的数据格式一样。
- **数据搬家**（11-02 20:0x，用户同意）：5090-6 的 `/data` 到了 99%（这次的运行目录占 76 GB），7 份导出和原始 HDF5 用内网直传搬到 5090-2 的同名路径（`rsync --checksum` 核对 0 差异）后删了 5090-6 上的 `output/`，5090-6 回到 98 GB 可用，5090-2 剩 59 GB（98%，也偏紧）；`registry.json` 位置改成 5090-2。服务器之间其实同在一个内网（22 端口互通、约 600 MB/s），之前「不能直连」的说法不对：缺的只是授权，5090-2 又关了代理转发。现在 5090-2 有专用传输密钥 `/root/.ssh/cluster_xfer`，已加进 5090-4、5090-6 的 root `authorized_keys`（限 `from="192.168.0.0/24"`，原文件有备份），只能从 5090-2 拉 / 推；内网地址和用法在本机 `.agent/ops.local.md`。
- **卡片改成变体**（11-02 20:1x，用户要求）：图案卡、分拣卡原来每张都是一个本体，而且图案卡 3–9、分拣卡全部、标记、托盘在平台上没有归到「积木库」（记录没有 `library`，页面按来源退回 Real2Sim / RoboDojo）。现在 `make_pattern_cards.py`、`make_sort_cards.py` 给 00001 起的卡写 `variant_of` 指向同类别的 00000；共享库里 18 张卡的 `metadata.json` 已加上（备份 `/data/robodojo-assets/backups/blocks-cards-variants-20261102-201137/`），`r2s scan` 后平台上卡片只剩两个本体；19 个物体经接口设 `library=blocks`，积木库目录下的 110 件现在都在「积木库」。标记、托盘各只有一件，仍是本体。之后（用户要求）`index.html` 的 `autoLib` 加 `DIR_LIBS`：文件在 `Assets/Object/Blocks`（`auto.library` 为 `Blocks`）的物体，没设 `library` 时默认归「积木库」（平台上有这个库时），新装进积木库的资产不用再手动设；手动设了的照旧优先。验证：`node --check` 页面脚本；截取 `libOf` / `autoLib` 用 node 跑了积木本体、积木变体、孪生、官方物体、没有积木库时 5 种情况。只改页面，`split.sh gateway` 上线。
- **剩余**：7 份数据都没上传（ModelScope / OSS）；原子任务和新的 7 个造型还没有测试基准（`block_pattern@v1` 只有前 3 个造型）。下一会话入口：`scripts/datagen/registry.json` 末尾 7 条；数据在 5090-2 `/data/robodojo-runs/blocks-expand-20261102-114417`（和 `…-rot`）的 `output/datagen/`，代码和资产副本还在 5090-6 的同名目录。

### 仿真评测和数据生成提速（2026-11-02，`chongzheng/sim-throughput`）

- **用户要求**：系统排查 `5090-2` 上仿真评测和数据生成慢在哪里，然后按用户选的五项改：并发（`run_batch` 默认每卡 4 个、关多卡渲染、评测入口也限单卡）、不渲染 `cam_head_right` 和 `cam_third`、去掉多余的 Python 拷贝、回合间不重建 stage、实测关掉 Kit UI 扩展。
- **排查结论**（py-spy 加计时，积木分拣 `g1d_sort_blocks_by_color` 和倒半杯）：单进程一步 176 ms（积木）/ 360 ms（倒豆），其中物理 45–53%、渲染 13–21%，GPU SM 只有约 20%，瓶颈是每个进程串行的 CPU 物理和 Python，GPU 是空的。`run_batch` 原来一个分片一个进程、默认每卡 1 个，并发数受分片数限制（积木那批只起了 3 个进程）。多卡渲染默认开着时，每个进程在所有卡上各占 1–3 GB。脚本专家自己的计算（如 `folder_return` 的 IK）是另一个会话的，没动。
- **改动**：
  - `run_batch.py`：队列改成（分片, `--chunk` 个布局，默认 10），默认 `--per-gpu 4`；worker 用 `CUDA_VISIBLE_DEVICES=<卡>` 加 `--device cuda:0`，日志 `worker_<seed>_<首个布局>.log`，退出码 0 但没录完的布局重新入队。测试 `test_a_shard_splits_into_chunks_of_layouts`。
  - `src/eval_client/main.py` `add_single_gpu_kit_args`：所有入口都关多卡渲染；只看见一张卡时补 `--/renderer/activeGpu=<卡> --/physics/cudaDevice=0`（Vulkan 不受 `CUDA_VISIBLE_DEVICES` 限制）。`collect.py`、`replay.py`、`collect_office_beans.py`、`remote_policy.py` 里各自的 `multiGpu=false` 去掉了。
  - `TiledCaptureManager` 取图缓冲区原来硬编码 `cuda:0`，改成 `/physics/cudaDevice` 那张卡。
  - 相机白名单：`TaskEnv._keep_only_cameras` 读 `eval_cfg.observation.vision.cameras`，不在列表里的相机不创建（未设置时全部保留，列了不存在的相机直接报错）。G1-D 的 14 个 env 配置（`g1d_aurora_lite_ws` 除外，它的头部是双目）列了 `cam_head`、`cam_left_wrist`、`cam_right_wrist`。
  - `get_obs_batch` 深拷贝 obs 时跳过图像数组（每帧都是新数组）。
- **没做的两项**（实测后决定）：精简 Kit experience（去掉 37 个 UI 扩展、视口换 `omni.kit.viewport.rtx`）一步 163 ms 对 164 ms，只快了启动约 5 s，不值得冒画面不一致的风险；IsaacLab 自带的 `headless.rendering.kit` 渲染频率不同，相机建不起来。回合间重建 stage：两回合之间 13.1 s 里关 stage + `launch_sim` 只占 2.6 s（约一回合的 1.4%），其余是重新加载布局、预热和稳定性检查，软重置也省不掉，而 `reload_scene` 不关 stage 的路径上游从没跑过，所以不改。每步重复的 `is_episode_end()` 只读列表，逐步检查在 `reward_manager.step()`，也不改。
- **验证**（`5090-2`，运行目录 `/data/robodojo-runs/perf-fix-20261102`，GPU 3/5，积木分拣 seed 900）：单进程 176 → 164 ms/步；单卡 4 进程 268–275 → 234–240 ms/步，4/4 成功，每进程 6.6 GB、合计 26.9 GB、SM 89%，单卡吞吐约旧单进程的 3 倍。同一布局新旧代码首帧 PSNR：腕部 45–46 dB、头部 40.7 dB（同一版本跑两次是 42.8 dB，差异在手臂边缘），`CUDA_VISIBLE_DEVICES` 方式和所有卡可见方式之间 42.7–48.5 dB。所有卡可见时每个进程在其余每张卡上留约 246 MiB 上下文，所以 `run_batch` 改用 `CUDA_VISIBLE_DEVICES`。`run_batch` 端到端（本地布局副本，没写共享库）：2 个分片 × 4 个布局、`--chunk 2`、单卡 4 个 worker，8/8 通过验收、退出码全 0、约 11 分钟，worker 只在 GPU 3 上，HDF5 只有 3 路相机。本机 `bash scripts/check.sh origin/main`（uv 临时环境）172 passed、4 skipped。倒豆任务没有重跑新代码。
- **剩余**：上游 `scripts/eval_policy.sh` 路径（dual X5 榜单）只经过 `main.py` 的改动，没在 GPU 上跑过；`cam_third` 不再出视频，要看第三人称时临时去掉配置里那一行；`folder_return` 等脚本专家的 IK 很慢（一回合约 14 分钟，几何计算占 49%），归那个会话。
### 数据质检页：简洁但不缺信息（2026-11-02，`chongzheng/platform-qa-layout`）

- **用户反馈**（截图）：左栏每份采集数据是三行机器字符串（编号在下划线处断行、任务编号再写一遍、「通过 0 · 拒绝 0 · 待审 100」）；列表每行重复同一个任务、配置和采集数据名，「仿真 / 自动检查 / 质检」三列被挤出视野。
- **做法**（只改 `index.html`）：
  - 左栏：每份采集数据第一行是任务中文名 + 轮次（`qaPartLabel`：`taskName` + `qaRound`，如「按形状分拣积木 · r1」），第二行是原始编号（等宽小字、单行省略、悬停看全名），第三行是进度条（通过绿、拒绝红、其余灰）加只列非零项的计数（「全部待审」「通过 60 · 拒绝 4 · 待审 36」）。「整个数据集 · 3 份」、全部回合、不属于采集数据同样带进度条。
  - 列表：当前列表里所有回合都一样的任务、采集数据、配置、策略、seed 在列表上方写一行（`.qa-scope`）；列只剩「回合 · 仿真 · 自动检查 · 质检」，回合格写「布局 N #i」，第二行只写各回合之间不同的字段（全部回合里是任务、轮次、配置、策略、seed；一份采集数据里没有第二行）。采集数据的策略名就是它自己，不再显示。任务 / 配置 / 策略筛选只有一个取值时隐藏。
  - 审核面板标题改为「布局 N · #i 任务中文名」，下一行任务编号（有中文名时）、采集数据、配置、seed。
- **验证**：`bash scripts/check.sh origin/main` 170 passed、5 skipped；`node --check` 页面脚本。本机临时平台（造的 3 份采集数据各 100 回合 + 7 个评测回合）浏览器 1440 / 1680 宽：一份采集数据、整个数据集、全部回合、不属于采集数据四种范围下核对了每行第二行和上方共同信息没有重复也没有丢字段，1680 宽时四列都在视野内，有通过 / 拒绝时进度条比例和文字对。本地库里任务没有登记名，中文名是在页面内存里补的；线上任务已登记，会直接显示。
- **上线**：[PR #99](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/99) 合并 `3ba5430`，11-02 14:5x `split.sh gateway 3ba5430`（网关和仿真后端当时都是 `136f51b`，只改了页面）。
- **数据集抽屉的组成表**（用户随后截图：一行撑满抽屉，其余行和右侧列看不到）：原因是 8 列挤在约 690 px 的抽屉里，「位置」列的长路径设了 `word-break: break-all`，被挤成一字一行。`simdsPartRows` 改为 5 列（勾选、采集数据、回合、帧、上传、质检）：采集数据一列写任务中文名 · 轮次（链到任务）、registry 名、位置，后两行单行省略、悬停看全文，这一列占满剩余宽度（`.simds-parts td.part`）；质检列用和质检页左栏同一个进度条（`qaProgress`，从 `qaSide` 里提出来），有回合时点它到数据质检。验证：本机临时平台（仓库 `registry.json` 的 9 份采集数据 + 造的 300 回合）1440 宽抽屉里 9 行各约 71 px、表格不横向滚动；质检页左栏不变；`bash scripts/check.sh origin/main` 170 passed、5 skipped。只改页面，`split.sh gateway`。
- **审核面板显示指令**（用户：单个样例只有视频，没有 prompt）：`qc_publish.py` 早就把每回合的 `instruction` 写进 `_result.json` 的 `details`（线上已发布的 9 份采集数据 1300 回合都有），只是 `server.scan_episodes` 没读。现在读进回合的 `auto.instruction`，审核面板标题下一条「指令」（`.qa-instr`），没有时写明原因。评测回合原来不记指令：`src/eval_client/eval_env.py` 写 `details` 时加 `instruction`（`obs_manager.instruction[env_idx]`，即这一回合 `reset` 时抽给策略的那句；没有指令时是空字符串），之后的评测才有，旧评测结果（线上 7 个回合）仍显示「没有记录」。顺手修质检列表在「全部回合」里第二行过长时又把「自动检查 / 质检」挤出去：回合列占满剩余宽度、单行省略（`td.qa-ep`）。
  - 验证：`test_episodes_and_store` 加了指令断言，`bash scripts/check.sh origin/main` 171 passed、5 skipped；本机临时平台浏览器 1680 宽：采集数据回合显示指令原句，旧评测回合显示「没有记录（结果写于平台记录指令之前）」，列表四列都在视野内。`eval_env.py` 的改动没在 GPU 上跑评测（只多写一个字段；`obs_manager` 在构造时无条件创建，`reset` 时一定给每个环境设一句字符串）。
  - 上线：[PR #102](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/102) 合并 `4a5d715`，11-02 15:14 `r2s deploy 4a5d715`（上一个 `136f51b`；其间 `src/real2sim_platform/` 只有本会话的改动）+ `split.sh gateway 4a5d715`。核对：线上状态库 1300 个采集回合都有 `auto.instruction`，8 个评测回合没有。

### 仿真平台「数据集」页：多个任务的采集数据组成，有版本（2026-11-02，`chongzheng/platform-sim-datasets`）

- **用户要求**：仿真平台「数据」下应有「数据集」子页，一个数据集包含多个任务采集的数据。用户选：在页面上建（像测试基准，有版本，草稿 → 发布后锁定组成）；原来叫「数据集」的那层（一个任务一轮导出的 100 条，质检左侧按它分组）改叫「采集数据」，质检改成先数据集、再采集数据；先建「积木 v1」和「倒豆 v1」。
- **后端**：`sim_datasets.py`（新）：记录 kind `simdataset`（`dataset` 已被数据平台占用，网关会把 `kind=dataset` 转去 dsw-1），编号 `<标识>@v<n>`，状态草稿 / 已发布 / 弃用，`parts` 是 `scripts/datagen/registry.json` 里的名字（`parts()` 读它，`/api/info` 的 `datagen_parts` 给页面）；`DEFAULTS` 两个草稿 `blocks@v1`（搭积木 + 两个分拣）、`beans@v1`（深圳倒豆 500、倒半杯 100、办公室量杯两份），平台启动时没有就写入（`seed_defaults`）。`server.py`：PUT 规则同测试基准（只限仿真平台管理员；新的只能是 @v1；发布或弃用后不能改 `parts`，409；`parts` 必须在 registry 里、不重复），`POST /api/simdataset-fork` 新建版本（`benchmarks.fork` 加了 `kind` 参数），删除只限管理员。测试 `test_sim_datasets`。
- **页面**：「数据」板块：任务定义 · 数据采集 · **数据集** · 数据质检。数据集列表（版本、状态、任务、采集数据份数、回合、帧、质检进度），抽屉里组成表（每份采集数据的任务、回合、帧、上传状态、质检进度可点到质检、位置；草稿可勾选组成）、说明、版本，「在数据质检里看」「新建版本」；「新建数据集」表单。质检左侧：全部回合 / 每个数据集（整个数据集 + 各份采集数据）/ 未归入数据集的采集数据 / 其他回合（`UI.qa.set` + `UI.qa.dataset`）。
- **验证**：本机临时平台（400 回合）：两个默认数据集写入，列表合计对（积木 3 份 300 回合 343,851 帧），抽屉组成表和候选、质检选「积木 v1」只剩它的 300 回合；`bash scripts/check.sh origin/main` 170 passed、5 skipped（含 `test_sim_datasets`）。浏览器截图那会儿一直超时，用页面 DOM 核对的。
- **上线**：要 `r2s deploy`（后端新 kind、默认数据集）再 `split.sh gateway`（页面）。

### 「数据集」板块改名「数据平台」，加看板 / 质检 / 查询占位页（2026-11-02，`chongzheng/platform-data-platform`、`chongzheng/platform-data-pages`）

- **用户要求**：产品栏里和「仿真平台」并列的「数据集」改成「数据平台」，后面承载数据统计、质检、查询。
- **做法**：只改用户看得到的板块名：产品栏标签、页面标题、登录页副标题、数据平台页眉题（`BanzhiFlywheel · Data Platform`）、成员管理的角色列和角色文字（「数据平台管理员 / 查看」）、后端断连提示（`gateway.py` 的 `LABELS["data"]`、页面 `downNotice`）、`datasets.py` / `core.py` 的两句报错，以及 README、`SPLIT.md`、`DATASET_INVENTORY.md`。指数据集条目本身的文字（「新增数据集」「数据集列表」等）不变。内部标识全部不变：地址 `#datasets`、`ds_admin`、账号接口的 `datasets` 字段、`/api/datasets/*`、`kind=dataset`，所以旧链接、已有权限和 key 照常可用。仿真平台「数据」板块里的「数据质检」没挪。
- **验证**：`bash scripts/check.sh origin/main`（uv 临时环境、ruff 0.11.7）169 passed、5 skipped，`test_split.py` 的 502 提示断言改成「数据平台」；本机临时平台浏览器里看了产品栏、`#datasets` 页（标题「BanzhiFlywheel · 数据平台」）和成员管理（「数据平台角色」列）。已合并（[PR #93](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/93)，`c4396d2`），11-02 10:2x `split.sh gateway c4396d2`、`split.sh data c4396d2` 上线（上一个 release：网关 `a6407d7`、数据后端 `81fb5f9`）；仿真后端没动（拆分后这几处文字不经它）。上线后核对：`split.sh status` 两条隧道和两个服务都在，公网首页 200 且是新名字，阿里云本机探两个后端未签名请求都回 401。
- **占位页**（用户随后要求：看板、质检、查询先占位）：`index.html` 的 `DATA_PAGES`：数据平台在产品栏下有一排页面导航（复用仿真平台第三排 `#pages` 的样式，`.app.no-sub` 时 `--sub` 为 0，所以它吸顶在产品栏下，数据集页左栏改按 `--top` 吸顶），顺序「看板 `#data-dash` · 数据集 `#datasets` · 质检 `#data-qa` · 查询 `#data-query`」；`DATA_TODO` 里的三页标「待实现」，页面只有标题、一句规划用途和「待实现」空状态。产品栏「数据平台」回到上次打开的数据平台页（`UI.navLast.dataPlatform`），默认数据集。没有新接口。
  - 验证：`node --check` 页面脚本、`bash scripts/check.sh origin/main` 169 passed、5 skipped；本机临时平台浏览器：四页切换、三页「待实现」；逐页量了 `#pages` / `.side` 的显示和 `--top`（数据平台四页 100 px、数据质检 156 px 三排照旧、成员管理 56 px 无页面排、总览 112 px）。
  - 上线：[PR #96](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/96) 合并（`a5771a4`），11-02 10:4x `split.sh gateway a5771a4`（自 `c4396d2` 起只改了 `index.html`，数据后端仍是 `c4396d2`）；`split.sh status` 正常，公网首页 200 且是新页面。
  - 工作区里出现过一处来历不明的未提交改动（3 处「数据平台管理员」改回「数据集管理员」），用户确认不是他改的，已丢弃；`main` 和线上都是「数据平台管理员」。

### 仿真平台导航分三个板块（2026-11-02，`chongzheng/platform-nav-groups`）

- **用户要求**：仿真平台其实是资产、数据、评测三个板块，十个入口平铺太多，要分层。
- **做法**：`index.html` 的 `NAV_GROUPS`：第二排导航只有「总览 · 资产 · 数据 · 评测」，第三排（`#pages`，44 px、下划线标当前页，总览时不显示，`.app.has-pages` 时 `--top` 加上它）列当前板块的页面（资产：场景重建、物体资产、本体管理、研究资产；数据：任务定义、数据采集、数据质检；评测：模型评测、测试基准）；点板块回到它上次打开的页面（`UI.navLast`）；板块显示其页面的待办角标之和（待审回合、待审核场景 / 物体），打开时也显示（原先打开就隐藏，点击时数字消失、整排左移，用户觉得影响观感）。各页地址（`#qa` 等）不变。最初（PR #91）板块和页面挤在同一排、中间一条竖线，用户觉得层级仍不清楚，改成两排（PR #92）。
- **验证**：本机临时平台浏览器：两排都在、总览时第三排隐藏、数据质检页 `--top` 156 px 且左侧栏吸顶在第三排下；点「数据」到任务定义、资产板块显示角标 5（待审核场景）；再点「资产」回到物体资产；页面脚本 `node --check` 通过。只改页面，上线用 `split.sh gateway`。

### 任务定义页加「状态」筛选（2026-11-02，`chongzheng/platform-task-status-filter`）

- **用户要求**：任务定义增加按状态筛选。
- **做法**：`index.html` 任务定义工具栏在「能力维度」后加「状态」下拉（`UI.taskStatus`，默认全部），选项按表格里看得到的两种状态：定义列（`defState`）的「定义已锁定」「定义可修改」「只有代码（未登记）」，和任务名后标签的「待实现」（登记了、还没有代码）「已实现」（有代码模块）；和维度、搜索叠加。
- **验证**：本机临时平台浏览器里选「定义可修改」只剩可修改的任务、计数随之变化；`bash scripts/check.sh origin/main` 169 passed、5 skipped。只改页面，上线用 `split.sh gateway`。

### 「数据质检」按数据集分层，新采的数据集进质检（2026-11-02，`chongzheng/platform-qc-datasets`）

- **用户要求**：数据质检里没有新采集的分拣数据和之前的搭积木数据；质检页改成左侧一级先选数据集（一个任务可能对应多个数据集，比如 RSI 各轮）。
- **原因**：平台的回合只来自 eval root（`5090-2:/root/RoboDojo/eval_result/`）里带 `_result.json` 和每路相机 mp4 的目录；采集产出的是运行目录里的 HDF5 和 LeRobot，从没转过去（深圳 500 条当时是一次性脚本转的）。
- **做法**：`scripts/datagen/qc_publish.py`（由那次的一次性脚本收进仓库）：按导出数据集的 `collection_quality.json` 把每个回合的三路 JPEG 帧编成 H.264（CRF 28），写成 `RoboDojo/<任务>/<数据集>/<env 配置>/<seed>_train/datagen/`，`_result.json` 带 `dataset`、`round`；`server.scan_episodes` 读这两个字段进回合的 `auto`。`index.html` 质检页三栏：左侧「全部回合」、数据集（名称、任务、轮次、回合数、通过 / 拒绝 / 待审）、「其他回合」（不属于数据集的评测、演示）；中间的筛选和列表只在选中的数据集里；审核面板写明数据集；「导出质检通过清单」按数据集筛选并带 `dataset`。`scripts/datagen/SKILL.md` 加第 9 步。
- **已发布进质检**（每 100 回合约 150 MB，`rsync --ignore-existing` 到 eval root 后 `r2s scan`，回合 507 → 907）：`g1d_office_build_block_pattern_100`、`g1d_office_sort_blocks_by_color_100`、`g1d_office_sort_blocks_by_shape_100`、`g1d_lab_pour_half_cup_red_beans_eps380_100`（另一会话今天采的倒半杯）。转码在源机器的 `/data/robodojo-runs/qc-publish-20261102/`（5090-4、5090-6）。全部是「待审」，质检结论要人点。
- **没做的**：RSI 各轮数据不在 `registry.json`、没转进来（发布时照第 9 步，每轮一个数据集名）；三份旧格式的办公室量杯数据（`trajectory.npz` / legacy 导出）`qc_publish.py` 读不了。
- **验证**：本机 `bash scripts/check.sh origin/main`（uv 临时环境、ruff 0.11.7）169 passed、5 skipped；`test_episodes_and_store` 加了数据集字段；本机临时平台（eval root 为这 400 回合 + 2 个非数据集回合）用浏览器看过：左侧 4 个数据集和「其他回合」、选数据集后列表只剩 100 条、第一条自动选中、三路视频能播。线上部署和网关部署见提交记录。

### 分拣任务登记、采集、测试基准（2026-11-01 晚，`chongzheng/task-blocks-sort-collect`）

- **用户要求**（/goal）：开始设计、采集分拣任务，并加入积木的测试基准；用户选了新建独立基准 `block_sort@v1`，GPU 可用 5090-4 到 5090-6 的空卡，也可以和利用率低的卡共用。
- **平台**：`g1d_sort_blocks_by_color`（按颜色分拣积木）、`g1d_sort_blocks_by_shape`（按形状分拣积木）按代码写定义登记，登记即锁定（`real2sim/tasks/<任务>/registration.json`）；示例视频是仿真专家四视角（seed 1 布局 0，在平台状态目录，`videos/` 不入库）。采集轮次 `g1d_sort_blocks_by_{color,shape}-r1` 已「已完成」。基准 `block_sort@v1`（已启用，L1）：两个条目，`g1d` seed 900 各 30 个布局，布局已装 5090-2 共享库（新增 60 个文件，清单 `/data/robodojo-assets/backups/block-sort-bench-install-*.added.txt`）。脚本专家基线 `scripted-block-sort-v1-20261101`：颜色 30/30、形状 30/30（Wilson 95% 88.6%–100%），「已完成」。
- **代码**：采集插件 `scripts/datagen/plugins/g1d_sort_blocks_by_color.py`（形状变体的插件直接复用它）：验收 `sorted_v1`，每块积木中心在它托盘的内腔（外框减 5 mm 壁）里且低于托盘顶，托盘移动 < 2 cm、倾斜 < 5°，卡片移动 < 1 cm，两手张开 ≥ 0.8，连续 30 帧；记录积木、托盘、卡片位姿和夹爪开度，审计逐帧重算。`prepare_block_pattern_layouts.py` 加 `--task`（任何 `PATTERN_TASKS` 里的任务）。测试 `test_block_sort_audit_checks_trays_cards_and_cavities`。
- **采集**：5090-6 `/data/robodojo-runs/block-sort-r1-20261101-153019`（代码 `ce0b87a`），候选 seed 640 / 650 各 150 个（split=train），分片 641–643 / 651–653。两个变体各 103 回合，**全部合格**；导出 `g1d_office_sort_blocks_by_color_100`（108571 帧）、`g1d_office_sort_blocks_by_shape_100`（108909 帧），各 3.7 GB，`audit.py` 通过，开环回放各 3 回合全部重新合格（手臂 ≤ 8.2e-4 rad）。已登记 `registry.json`（`incomplete`：没上传）。指令同样固定一句英文「Put each block into the tray whose card matches it.」。
- **踩到的坑**：
  - `git archive` 给子模块建空目录，`ln -s` 会把链接建进空目录里（`XPolicyLab/XPolicyLab`），结果 Kit 报「No device could be created」、eval client 找不到 `client_server`。建运行目录时先 `rmdir XPolicyLab third_party` 再链接。
  - `collect.py` 不要设 `CUDA_VISIBLE_DEVICES`，照 `run_batch.py` 传 `--device cuda:<卡> --device_id <卡>`。
  - `run_batch.py` 的 `status.json` 里 `accepted` 不是实时的，进度数 `raw/seed*/episode_*.json`。换卡续跑：放 `STOP` 让工作进程跑完手上的回合，再 `--resume --gpus ...`（并行数上限是分片数）。
  - 5090-6 没有共享库，也没有 `robodojo-lerobot`：运行目录的 `Assets/` 从 5090-4 运行目录只拷办公室要用的部分（Background、Sensor、Traj、Material 的 `Base`/`Fluid`/`Garment`/`Templates`/`material_0122`/`material_0564`、`Room/real_scene1`、`Robots/g1d`、积木库），经本机中转 1.5 GB 用了 31 分钟（当时以为服务器之间不能直连；11-02 晚核实内网是通的，现在 5090-2 可用专用密钥直传，见「最近任务」第三节）；导出用运行目录里的 `lerobot-venv`（RoboDojo 环境的 python `--system-site-packages`，按 5090-4 `robodojo-lerobot` 的 `pip freeze` 精确版本装，去掉 torch / nvidia，lerobot 0.4.4）。
  - 18:13 平台切到网关后，后端只认网关签名：agent 调接口照 `ops.sh scan` 用 `platform.env` 的 `R2S_GATEWAY_SECRET` 给每个请求签名（`via: agent`）。本机和服务器的 `/tmp/r2s_api.py` 被几个会话共用、互相覆盖过，脚本要用自己的文件名。
- **验证**：本机 `bash scripts/check.sh origin/main`（uv 临时环境、ruff 0.11.7，合并 `474cd8c` 之后）169 passed、5 skipped；GPU 上：探针 2 回合、采集 206 回合、导出读回、审计、回放 6 回合、基线 60 回合（`_result.json` eval_time 各 15、退出码 0）。没在浏览器里看线上平台，用平台 Store 读到任务锁定、轮次和评测「已完成」并带结果。
- **剩余**：两个数据集没上传；指令固定一句英文的框架行为没改（要用户决定）；分拣专家过中线放置时跟踪误差偶尔大，这一轮没出失败。

### 平台 API key + 拆分成网关和两个后端（2026-11-01 傍晚，`chongzheng/platform-split-apikeys`，PR #85，18:13 上线）

- **用户问**（/goal）：平台的两个板块（仿真在 `5090-2`，数据集在 PAI OSS / `dsw-1`）能否把网页直接放阿里云，两台机器各开服务给网页实时访问，做到隔离；以及给每个用户建 key 读写平台数据，不许删除，修改要有权限、只能改自己权限内的。
- **现状核对**（只读）：阿里云 2 核、1.8 GB、系统 Python 3.6.8（`server.py` 要 3.10），上面另有 mihomo、DSW 隧道等服务，`dnf` 有 `python3.11`；现在的公网入口 10081 就是 `5090-2` 反向隧道直接绑在阿里云 `0.0.0.0` 上。`dsw-1` 是 DSW 容器（PID 1 是 tini，supervisord 是平台自己的，不能用），Python 3.12，`/mnt/workspace` 是持久 NAS，`/root` 是容器层；已有一条 autossh 反向隧道到阿里云（10000 → ssh）。数据集盘点现在是 `dsw-1` 扫描 → 拷到 `5090-2` 合并 → `r2s publish`。
- **代码**（`src/real2sim_platform/`）：
  - `core.py`（新）：`Store`（从 `server.py` 原样移出，`server.Store` 仍可用）加 `api_keys`、`members` 两张表；`Store.update(..., creator=)` 给新建的记录写 `_creator`（不能由请求写入，扫描出来的记录不算谁建的）；账号、登录、改密码、成员、key 的接口做成 `AccountRoutes`；网关签名 `sign_identity` / `verify_identity`（HMAC-SHA256 签 时间戳 + 方法 + 路径 + 身份，5 分钟有效）；`key_refusal`、`may_change` 是 key 规则。
  - **key 规则**：`Authorization: Bearer r2s_<id>_<secret>`；只读 key 只能 GET；读写 key 能新建、能改本账号的记录（`_creator` / `owner` / `submitter` / `assignee` 是本账号），板块管理员的 key 能改本板块全部记录；任何 key 都不能 DELETE、不能碰登录 / 密码 / 账号 / key 接口；权限随账号当前角色（访客的写 key 仍不能改仿真平台）。库里只存 SHA-256，默认 90 天、最长 365 天，每人最多 20 个，系统管理员能看、能撤销所有人的。网页登录的人规则不变。访客也能建 key（`GUEST_WRITES` 加了 `/api/keys`）。
  - `datasets.py`（新）：数据集修改的校验和接口（从 `server.py` 移出），加 `GET /api/datasets/inventory`（页面改从这里取盘点，不再用 `/file?path=<root>/output/...`）和 `GET /api/datasets/status`（盘点日期、条数；每个数据集 `_stats/*/summary.json` 的进度，最多每分钟读一次 OSS；正在跑的 `ds_scan.py` 进程数）。
  - `server.py`：`--gateway-secret FILE`（或环境变量 `R2S_GATEWAY_SECRET`）时只认网关签名、不处理账号；`PUT /api/_members` 收网关推来的显示名（只认网关自身签名，不动原 `users` 表）；`GET /api/_health`；`GET /api/sim/status`（nvidia-smi 每卡使用率、显存、温度和卡上进程的工作目录，缓存 10 s）。不带这个参数时行为同以前，另加 key。
  - `data_service.py`（新，`dsw-1`）：数据集后端，自己的 SQLite，`--import-from` 导入旧平台库里的数据集修改。`gateway.py`（新，阿里云）：页面、账号、key，按路径把 `/api/datasets/*`、`kind=dataset` 转给数据后端，其余（含 `/file`）转给仿真后端，请求体和响应都 1 MB 分块流式转发（视频 Range、2 GB 上传）；后端连不上回 502，`/api/backends` 报两个后端状态；`--import-accounts` 导入旧库的账号和未过期会话（公网地址不变，已登录的人不用重登）。
  - `index.html`：右上角「密码与 API key」抽屉里建 / 列 / 撤销 key（明文只显示一次，附 curl 示例）；总览加「仿真服务器实时状态」GPU 表，数据集页加「盘点与 OSS 扫描进度」，开着页面每 30 s 刷新；一个后端加载失败时顶部提示、另一个板块照常。
  - 部署：`split.sh`（新，本机运行：`install-gateway`、`install-data`、`gateway|data SHA`、`rollback`、`status`）；`ops.sh scan` 在 `platform.env` 有 `R2S_GATEWAY_SECRET` 时改用签名；`scripts/datasets/ds_sync.sh` 在 `dsw-1` 上有 `/mnt/workspace/r2s-data/state/dataset_inventory.json` 时就地更新那份，否则照旧发布到 `5090-2`。架构、切换和回滚步骤：`SPLIT.md`。
- **决定**：网关用标准库写，不引入 nginx（阿里云资源小、上面已有别的服务，部署只拷本目录）；两个后端各一把密钥；`dsw-1` 的库放 NAS、代码和密钥放容器层（实例重建后重跑 `split.sh install-data`）；数据服务不在线重算 `ds_report.py`（要读 OSS 上全部单元，且 OSS 并发上限 8），只读已汇总的 `summary.json`。
- **验证**：`bash scripts/check.sh`（uv 临时环境，Python 3.11）通过：168 passed、5 skipped；新 `test_split.py` 3 项（签名篡改 / 过期 / 换密钥都拒；key 的读写、禁删、他人记录 403、管理员 key、访客 key、撤销；网关 + 两个后端端到端：未签名直连后端 401、`_by`/`_creator` 来自签名身份、数据集修改只落在数据后端、Range 和 keep-alive、3 MB 分块上传、成员推送不动原账号表、数据后端停掉后数据集 502 而仿真照常）在 3.10 / 3.11 / 3.13 都过。本机起三进程（快照：`5090-2` 线上盘点文件、`dsw-1` 三个 `summary.json`）用浏览器看过：经网关登录、总览 GPU 表（注入 8 卡假数据看样式）、数据集页盘点 281 条 / 99 组和扫描进度、建 key 后 curl 读 67 个任务、建 / 改自己的记录 200、DELETE 和 `/api/keys` 403、停数据后端后提示条出现而仿真数据还在。`5090-2` 上只读跑了 `gpu_status` 用到的两条 nvidia-smi 查询和 `/proc/<pid>/cwd`，字段有效。
- **上线**（用户选「合并后整体切换」，11-01 18:10–18:15）：
  - 阿里云：`split.sh install-gateway`（`dnf` 装 `python3.11` 3.11.13，`/opt/r2s-gateway/{releases,state}`、`sim.secret` / `data.secret`、systemd `r2s-gateway`，`MemoryMax=300M`）；`authorized_keys` 先备份为 `authorized_keys.bak-real2sim-20261101-181048`，`5090-2` 隧道那行加 `permitlisten="127.0.0.1:18765"`（**旧的 `0.0.0.0:10081` 暂时保留，作回滚用**），新增 `dsw-1` 隧道一行（只许 `127.0.0.1:18766`）。阿里云登录 shell 会往 stdout 打横幅（`scp` 因此失败，传文件改用 `ssh … 'cat > f'`），shell 里还设了代理变量（`no_proxy` 含 127.0.0.1）。
  - `dsw-1`：`split.sh install-data` + `split.sh data 81fb5f9`；代码和密钥 `/root/r2s-data`，库、盘点、日志 `/mnt/workspace/r2s-data/state/`；盘点文件从 `5090-2` 状态目录拷来（`2026-10-31`，281 条 / 99 组），旧库的 1 条数据集修改已导入。服务和隧道两个循环是 `setsid nohup run.sh` 起的，**DSW 实例重启后要重跑 `split.sh install-data`**。
  - `5090-2`：`platform.env`、`tunnel.env` 备份为 `*.bak-split-20261101-181229`，加 `R2S_GATEWAY_SECRET=/data/r2s-platform/gateway.secret`（与阿里云 `sim.secret` 相同），隧道改 `127.0.0.1:18765`；`r2s deploy 81fb5f9`（顺带上线 #83 的 `scripted-pour-half-v2-20261101` 评测结果），`systemctl restart r2s-platform-tunnel`。
  - 阿里云网关导入 `5090-2` 库的 14 个账号和 37 个未过期会话（切换前一刻再导一次），18:13 启动，接管 10081。
- **上线后核对**（公网，管理员临时会话，用完注销）：首页 200、未登录 401；`/api/backends` 两个后端 ok（76 ms / 13 ms）；物体 2359、任务 72、回合 508、评测 21、基准 7；GPU 8 张都在用，进程工作目录读得到；盘点 281 条 / 99 组，扫描 13 个数据集里 2 个未完成；缩略图 200（WebP 4.8 KB，0.3 s）；浏览器经公网打开总览和 GPU 表正常；成员名单 14 人已推到 `5090-2`；`r2s scan` 走签名正常。生产上建了一把只读 key：读任务 72、读数据集状态 200、写返回「只读」、删返回「不能删除」，撤销后 401，现在库里没有 key。`5090-2` 和本机的数据库快照副本已删。
- **回滚**：阿里云 `systemctl stop r2s-gateway`；`5090-2` 把 `platform.env`、`tunnel.env` 换回 `*.bak-split-20261101-181229` 后 `systemctl restart r2s-platform r2s-platform-tunnel`（隧道回到公网 10081，`authorized_keys` 还允许）。之后网关上新建的账号、改的密码、key 和 `dsw-1` 上的数据集修改不会带回。

### 其他倒豆任务换新豆子、基准 v2、EWAM 预训练权重评测（2026-11-01 下午，`chongzheng/beans-other-tasks`）

- **用户要求**：按现在这版更新其他任务；从 dsw-1 拉两版 EWAM（`/mnt/workspace/wanghao/ewam_ws/weights/pretrain/{5000+g1,5000+g1+humanvideo}/15w/mp_rank_00_model_states.pt`）在倒半杯 L0 上测。用户选了：测倒半杯（不是深圳倒豆）；旧布局不覆盖，按新豆子生成新 seed，基准出新版本。
- **其他任务**：`prepare_bean_pour_layouts.py`（深圳杯或马克杯）、`prepare_office_beans_layouts.py`（办公室量杯）生成的布局显式取 `RED_BEAN_PHYSICS`（原来照抄模板的 0.2）；新增 `scripts/g1d/rebean_layouts.py`：把一个 seed 文件夹原样复制成新 seed、只换豆子物理。`g1d_pour_beans_cup_to_cup`（含 `cup_or_mug`、`measuring_cups`）和 `g1d_pour_water_into_cup` 的 `trigger_check` 是 `rising_edge`（源杯每次回正时检查），条件是生效的，**不用改**（上一节说它们和倒半杯一样不看条件，说错了）。
- **基准 v2**（平台 DB，都已启用）：`pour_half@v2` = `g1d_lab_beans_eps380` seed 951（满杯新豆子的 34 个 L0 布局）；`pour_beans@v2` = `g1d_shenzhen_lab_beans_collect` seed 901（seed 900 经 `rebean_layouts.py`，只换豆子，布局在 5090-2 运行目录 `sz-cupmug-eval-20261022/Assets`）。脚本专家基线 `scripted-pour-half-v2-20261101`：22/34（64.7%），已发布。
- **共享库**（用户同意）：5090-2 `/data/robodojo-assets/Assets` 新增 `Object/Real2Sim/Rigid/plastic_cup/0000{8,9}`、`Object/Real2Sim/Rigid/measuring_cup/00001`、`Eval_Layout/RoboDojo/g1d_lab/951`（44 个文件，全是新增，属主 1008、644；sha256 清单 `5090-2:/data/robodojo-runs/pour-half-20261101/install-20261101/sha256.txt`）。
- **EWAM 结果**（零样本，`pour_half@v2` 下两条评测 `ewam-5000g1-15w-pour-half-v2`、`ewam-5000g1hv-15w-pour-half-v2`，已发布）：两版都是 **0/33**（严格验收和任务判据都 0，布局 31 开局被拒）；没有一颗豆子进目标杯，`5000+g1` 平均碰洒高杯 5%、加人类视频那版 0.7%；看过的回合里手停在起始位置附近、没伸向杯子，夹爪在空中合上。它们是预训练底座、没在 G1-D 倒豆数据上微调，0 是预期。
- **EWAM 怎么接的**：两个权重是 `qpos_unified_eef_combined30`（30 维 = 关节 16 维 [L7, LG, R7, RG]，夹爪 Dex1 原始读数 0–5.4 + 两手 TCP 在头部相机光学系的 [xyz, rotvec, 夹爪] ×2；动作的后 14 维是相对条件位姿的偏移、不执行），动作块 16 步（`pos_embedding` 22 = 16 + 1 + 4）。约定取自用户给的 `rtx5090-180:/home/work/wenjj/InferenceMotusV2`（`scripts/motusv2_adapter/{adapter,eef_delta}.py`，正解用它自带的 `assets/g1_body29_hand14.urdf`，头部相机安装取 `d435_joint` 默认值）；降采样倍率取 4（G1-D eef30 微调配置，`test_adapter_combined30.py` 的 STRIDE；多源预训练配置是 3，这两个权重自己的配置没找到），16 个动作每 4 帧一个、从当前状态线性插值成 64 帧。服务端 `5090-6:/data/ewam-eval/serve_ewam_g1d_c30.py` + `code/cfg/g1d_pretrain_c30.yaml`（由 `serve_ewam_g1d.py` 生成，脚本 `c30/make_c30.py`），加载 missing=0 / unexpected=0。
- **在哪跑的**：`5090-4` 被 RSI 第 6 轮裁判占满（腾出的 GPU 6、7 也马上被占），改在用户指定的 `5090-6`：权重从 `dsw-1` 直传 `/data/ewam-eval/dl/{5000g1_15w,5000g1hv_15w}`（`dsw-1` 用 `/mnt/workspace/wanghao/ssh_config` 的 `5090_34146` 能直连，经本机中转只有 ~1 MB/s）；EWAM venv 叠在 RoboDojo 环境上，额外装了 diffusers 0.39.0、accelerate 1.14.0、timm、peft、ftfy、sentencepiece、transformers 5.8.1、websockets 15.0.1、pin 4.1.0（pin 要 `PYTHONPATH` 指到 venv 的 `cmeel.prefix`，否则导入到系统 2.7）；仿真运行目录 `5090-6:/data/robodojo-runs/ewam-pour-half-20261101`（`main@b7acc91` 的 archive + 从 `5090-4` 运行目录拷的资产子集，`Material/Fluid` 链到 `motus-lab-beans-20261023`）。每版两个服务端（GPU 0/4、1/6）、各 4 个仿真，16:42–19:00；跑完服务端已停。`5090-4` 上那份 `/data/ewam-eval/dl/{5000g1_15w,5000g1hv_15w}` 和 `serve_ewam_g1d_c30.py` 也在。
- **平台接口**：网关上线（PR #85）后后端只认网关签名，运行目录里的 `r2s_api.py` 改成照 `ops.sh scan` 的做法用 `platform.env` 的 `R2S_GATEWAY_SECRET` 给本次请求签名（`via: agent`），没有密钥时退回临时会话。

### 搭积木任务入库 + 按卡片分拣积木（2026-11-01，`chongzheng/task-blocks-ingest-sort`）

- **用户要求**：把照图搭积木任务入库（平台任务定义登记并锁定；跑一轮采集：脚本专家 100 条合格、导出 LeRobot、审计、登记 registry、平台显示这一轮；做成测试基准 `block_pattern@v1` 并跑脚本专家基线），再设计分拣任务：按颜色、按形状两个变体，收纳容器前放一张印着该类颜色 / 形状的卡片，指令只说「按卡片分拣」。
- **任务定义**：`real2sim/tasks/g1d_build_block_pattern/registration.json`（平台导出），已锁定。采集插件 `scripts/datagen/plugins/g1d_build_block_pattern.py`：验收 `pattern_built_v1`（比任务判据严：水平 10 mm、高度 6 mm、倾斜 6°、朝向 10°，两手张开 ≥ 0.8，连续 30 帧），审计按 `block_poses` 重算；`scripts/g1d/prepare_block_pattern_layouts.py` 按需生成更多布局（`--train` 标 split=train）。
- **第 1 轮采集** `g1d_build_block_pattern-r1`：5090-4 `/data/robodojo-runs/block-pattern-r1-20261101-102406`（GPU 0，3 分片 × 10 env，代码 `1afa53c`，10:34–13:59），候选 seed 600 共 150 个布局切成 611–613：106 回合 103 合格（3 回合是牌坊有积木倒了）。导出 `g1d_office_build_block_pattern_100`（LeRobot v3，126371 帧，3.7 GB；小房子 35、牌坊 31、拱桥 34），`audit.py` 通过，开环回放 6 回合全部重新合格（手臂 ≤ 5.4e-5 rad）。已登记 `registry.json`（`incomplete`：未上传），`real2sim/collections/g1d_build_block_pattern-r1/result.json` 已 `r2s publish`，平台上「已完成」。
- **测试基准** `block_pattern@v1`（平台 DB，已启用，L1）：`g1d_build_block_pattern` × `g1d` × seed 900 × 30 布局（三个造型各 10），布局已装共享库 `Eval_Layout/RoboDojo/g1d/900/`。脚本专家基线 `scripted-block-pattern-v1-20261101`：3 卡各 10 个布局，30/30（Wilson 95% 区间 88.6%–100%），`result.json` 已发布，平台上「已完成」。第一次跑两个进程同一秒启动，写进同一个结果目录互相覆盖（`_clobbered_2026-11-01_13-02-04`，不计入）：**并行跑 eval client 时启动要错开几秒**。
- **指令固定成一句英文**：`DescManager` 给每个 env 用同一个种子，`np.random.choice` 每回合都抽到同一句模板，这一轮 100 条全是「Use the blocks to build the shape on the card.」；评测时也是这一句，所以数据和评测一致，但不是任务定义里的中文。框架行为，所有任务都一样，没改。
- **分拣任务** `g1d_sort_blocks_by_color` / `g1d_sort_blocks_by_shape`（`task/RoboDojo/tasks/`，共用 `SortBlocksG1dCommon`；步数上限 1800）：桌子中间并排两只窄木托盘 `block_tray/00000`（70 × 130 × 25 mm，`make_block_tray.py`），每只后方平放一张 A7 分拣卡 `block_sort_card/0000x`（`make_sort_cards.py`：`00000–00004` 蓝红绿黄粉色块，`00005–00009` 正方体、圆柱、半圆柱、三棱柱、方片的灰色立体图标），两侧散放 4 块彩色积木（每类 2 块，每类 1 块或 0 块放在离它托盘远的一侧，所以积木在哪一侧不说明它进哪只托盘）。判据：每只托盘里是它卡片那一类的积木（`is_all_A_in_B` + 低于托盘顶），两手张开。指令「按卡片把积木分拣到托盘里」等，不点名颜色 / 形状。规则都在 `scripts/objects/block_sorting.py`，布局由 `build_asset.py` 的 `PATTERN_TASKS` 生成（seed 0–2 各 12 个）。
- **设计过程**（5090-4 `/data/robodojo-runs/block-sort-20261101-104154/logs/`）：两只大收纳盒放两侧、积木在中间时，过中线抓取 7/7 失败（手腕转不过去）、过中线伸手只到中线外 3 cm；改成托盘居中（±4.5 cm）、积木在两侧由同侧手抓。之后又修了四处：伸进 6 cm 宽的托盘松手，张开的手指会勾住托盘壁把它带走 → 托盘壁降到 2.5 cm，积木从壁顶上方 4 mm 松手投进去；半圆柱在 y -0.374 两次从指间滑出 → 分拣任务的扁平积木只放 y ≤ -0.40、|x| ≤ 0.18；投放前悬停 6 cm 时，过中线的手偶尔跟丢 12–60 cm → 分拣专用悬停 3 cm（`SORT_HOVER`）；两张卡都显示成第 0 张的颜色 → 每张卡的贴图在 usdz 里用自己的文件名（`make_pattern_cards.write_usdz(texture=)`，图案卡不变）。
- **专家结果**：最终代码（`s8_*`）在 seed 1 的 12 个布局上颜色 12/12、形状 12/12（`_result.json` eval_time 12）；上一版（悬停 6 cm，`s7_*`，seed 0）颜色 9/12、形状 10/12。剩下的风险是过中线放置：跟踪误差偶尔到 5–15 cm，靠投放的容差和对准修正救回来。
- **资产与平台**：托盘、10 张分拣卡（`check_object.py` 全部 OK）、两个分拣任务 seed 0–2 的布局、基准 seed 900 布局都已装 5090-2 共享库（新增 145 个文件，清单 `/data/robodojo-assets/backups/blocks-sort-install-*.added.txt`，没有覆盖）；预览已 `r2s publish`。`object_names.json` 加了托盘和 10 张卡的名称。
- **验证**：本机 `bash scripts/check.sh origin/main`（uv 临时环境、ruff 0.11.7，合并 `ae93e40` 之后）165 passed、5 skipped；新增 `test_block_sorting.py` 4 项（卡片编号、积木类别、托盘格位、散放区和卡片避开托盘）。GPU 都在 5090-4（5090-2 8 卡被占满）：采集、导出、审计、回放和基线如上；分拣专家 `s8_*` 两个变体各 12 个布局（代码同本提交，`SORT_HOVER` 之后没再改专家）。两个基线 seed 900 布局用 `1afa53c` 和本提交的生成器各生成一遍，30 个文件哈希一致。没在浏览器里看线上平台，用平台 Store 读到轮次、评测「已完成」并带结果。
- **剩余**：数据集没上传；分拣任务的登记、采集和基准见上一节（`chongzheng/task-blocks-sort-collect`）；指令固定一句英文的框架行为（见上）是否要改，要用户决定。
### 红豆按真机倒豆标定（2026-11-01，`chongzheng/beans-real-flow`）

- **用户要求**（/goal）：修复豆子使其和真实更接近（起因：倒半杯只装了约 850 颗，说是 PBD 满杯会卡住后整块滑出）。
- **真机参照**（`scripts/g1d/eps380_episodes.py tilt` → `real2sim/tasks/g1d_pour_beans_half_cup/real_pour.json`）：高杯装到 131 mm（17 cm 杯，ep0 头部首帧），按 FK 倾角峰值中位数 95.6°（p10–p90 86.7–98.9°，34 个参考站位回合；之前说的「真机只转 ~31°」是会合帧的手腕滚转，错的）；左腕视频里目标杯 86–90° 才开始接到豆子（6 个灰杯回合，人眼判读），之后 3–8 s 里随倾角从 ~90° 加到 ~98° 连续流入，倒到约半杯，即高杯的四分之一。
- **探针** `scripts/g1d/bean_tilt_probe.py`（`--policy_module`，不用机器人：高杯静置、抬 12 cm、绕杯沿按真机 35°/s 到 70° 再 2°/s 转，记录倒出比例随倾角、豆堆高度、倒在桌上的堆角；运行目录 `5090-4:/data/robodojo-runs/pour-half-20261101/output/bean_probe/`，布局 g1d_lab seed 990）。发现：
  - 「满杯卡住整块滑出」不成立：1740 颗在真机的平稳倾转下是逐渐流出的；整块滑出的是 850 颗那版（5% → 90% 只隔 6°）。之前看到的卡住和整块滑出来自专家的快速倾转和碰撞。
  - 1740 颗只堆到 77–83 mm（杯高 47%），不是 85%：生成用简单立方格子（堆积 0.52）而且只填流体网格内部，堆积密度和静置后差不多，网格比杯腔窄。新增 `Fluid.physics.spawn: {region: box, packing: hex}`（`env/scene_manager/objects/fluid.py`，填网格的包围盒、六方密排 0.74；默认不变），3123 颗堆到 129–131 mm。
  - 满杯时摩擦 0.2：82° 出 5%、92° 出 25%，堆角 13.5°（≈ atan 0.2）；**0.3：88° / 98°，堆角 18.5°**（真机 86–90° / 93–99°）；0.4：93° / 103°，23°。颗粒间摩擦系数 ×0.3 只在 1740 颗时显得好；粒径 4.5 mm、初始位置扰动都几乎没影响（扰动已删）。豆子–杯壁摩擦调高会推迟起流。真实红豆堆角约 25–30°，仍偏低。
- **改动**：`build_asset.RED_BEAN_PHYSICS` 摩擦 0.2 → 0.3（只影响以后生成的布局；已有布局和数据集的 `Fluid` 条目写着 0.2，`CONTRACT.md`、`ASSETS.md` 已注明）；`prepare_pour_half_layouts.py` 高杯按真机装满（高度缩放 2.15、box + hex、物理取 `RED_BEAN_PHYSICS`）；倒半杯任务判定改为按目标杯容量（新 `func_parser.is_fluid_fill_in_range` + `scripts/objects/round_cup_shape.py`，插件 half_cup_v1 用同一个 `fill_ok`），并且装填、两杯放回直立、松手要同时成立（原来的 `trigger_check` 在 "level" 模式下根本不看条件，倒到半空中就判成功；v1 基线 33/34 因此偏高）；专家按目标杯容量停倒（`HALF_FILL` 0.4）、首段倾转降到真机的 ~30°/s（`HALF_DRY_RATE`）。`collect_office_beans.in_round_cavity` 和插件的容量都改从 `round_cup_shape` 取。
- **验证**（5090-4，满杯 L0 布局 g1d_lab seed 951）：采集插件试跑 14/15 合格（装填 0.47–0.51、撒 1–12 颗、倒出高杯的 26%）；eval client 跑完整 L0 两轮都是 22/34（64.7%），失败的布局两轮不同，失败几乎都是**倒之前**（倾角 < 60°）高杯被碰到 / 手追上会合点时甩出 2–27%，倒的过程本身只多洒 1–2%（`fail_phase.py`）。杯对杯倒豆回归（办公室 seed 0 布局 0–3，只改摩擦）：0.3 和 0.2 都是 1/3、失败同样是够不到，成功的 87% / 88% 进杯。本机 `check.sh` 160 passed、5 skipped（新增 `test_fill_check`、布局里的新豆子物理）。
- **剩余**：专家搬满杯不够稳（会合时碰杯、手追位置），是满杯 L0 成功率 65% 的主因，下一步先看会合点源杯和目标杯 / 目标手的间隙；`g1d_pour_beans_cup_to_cup`（深圳 `cup_or_mug` 继承它）和 `g1d_pour_water_into_cup` 也用 `trigger_check` level 模式，成功判据同样不看条件，改它会改变 `pour_beans@v1` 等已发布评测的口径，没动，需要和用户确认；倒半杯 r1 数据（850 颗、摩擦 0.2）和新豆子不一致；L0 v2 基准、杯子和布局装 5090-2 共享库（用户已同意）还没做；L0 布局 31 开局就有 48 颗不在高杯（疑似首帧右手离杯太近）。

### 真机倒半杯：任务定义 → 采集轮次 → 小批量采集 → L0 孪生评测（2026-11-01，`chongzheng/pour-half-flow`）

- **用户要求**（/goal）：用 OSS「G1D 自采数据」里已采的 G1-D 真机倒豆子数据，在平台上跑通任务定义（示例视频登记、agent 起草、确认锁定）、采集轮次、仿真小批量 100 条合格回合（导出、审计、登记 registry、result.json 回填）、L0 孪生评测环境（站位、物体摆放、起始姿态按真机，做成测试基准并跑通一次评测），过程中改平台表单减轻填写负担并部署。
- **真机数据**：dsw-1 `/mnt/data/datasets/G1D-自采数据/G1D-PourBeansEps380`（LeRobot v3，380 回合，头部相机每回合一个视频）。参考站位的 34 个回合（`real2sim/tasks/g1d_pour_beans_half_cup/real_episodes.json`：指令、目标杯、两杯杯位（首帧 FK）、首帧 14 个手臂关节）由 `scripts/g1d/eps380_episodes.py` 抽取；站位 `stand.json`（相对 `g1d_lab` 后退 20.1 cm、左移 5.75 cm、偏航 -0.16°，robot `g1d_lab_eps380`、env `g1d_lab_beans_eps380`，桌面抬到 0.83 m）。
- **平台**：任务 `g1d_pour_beans_half_cup` 用第 0 回合（灰杯）、第 184 回合（蓝杯）的视频登记，agent 起草 `definition.json` 后代负责人确认锁定（锁定记录里写明是 agent 代确认）；成功判据：目标杯装到容量 30%–75%、两杯直立放回桌面并松手、洒落 ≤ 倒出量 5%。采集轮次 `g1d_pour_beans_half_cup-r1`（专家、100 条、spatial L1 = 真机杯位 ±3 cm）已提交，状态「采集中」。
- **任务与专家**：`task/RoboDojo/tasks/g1d_pour_beans_half_cup.py`（继承杯对杯倒豆，步数上限 1200，指令取布局里的真机指令或 `instructions.json` 模板）；采集插件 `scripts/datagen/plugins/g1d_pour_beans_half_cup.py`（验收 `half_cup_v1`，与锁定的判据一致）；专家 `half_cup_actions`：会合点相对底座取真机值（目标杯在底座前 40.7 cm、左 3.3 cm），目标杯抬 12 cm、左手握在杯口下 3.5 cm，倒出 90% 后两杯放回原位、松手后退。框架改动（只增不改）：布局可带 `Robot.init_joint_pos`（每个布局的起始关节，`RobotManager.reset(init_joints=)`）和 `Instruction`；eval client 每次 reset 后刷新指令模板（目标杯按布局变化时指令不再是旧的）。
- **调参发现**（5090-4 运行目录 `logs/`）：PBD 豆按真机 85% 满（~1740 颗）会卡住后一次滑出，所以源杯只装 ~850 颗（约半个目标杯）；这么低的豆堆要倾到 ~100° 才整块滑出（真机满杯只转 ~31°）。真机只抬 6 cm 时高杯会撞到拿目标杯的手（0–80% 进杯）；会合点近 4–7 cm 时右手到不了位、到位时的冲击把豆甩出 10–22%；抬 12 cm 并握低到杯口下 3.5 cm 后 4/4 合格、零洒落（`s3_*`）。豆量和倾角是已知的孪生偏差。
- **布局**：`scripts/g1d/prepare_pour_half_layouts.py`：`l0` 每个真机回合一个布局（真机杯位、真机首帧关节、真机指令），`g1d_lab` seed 950，34 个；`train` 每个真机回合附近两杯各 ±3 cm、目标杯随机，seed 600，240 个，`split=train`。都只在 5090-4 运行目录，未装共享库。
- **表单**（`index.html`）：测试基准页新增「新建测试基准」（名称、slug 校验、任务条目从任务 / env 配置 / seed 选，布局数自动带出），基准详情加「跑脚本专家基线」；采集轮次向导加 env 配置（候选列出所有 G1-D env 配置）；登记任务（11-01 上午按用户要求再改）：新任务只要求上传真机示例视频（去掉了真机数据集 / 参考回合，不同服务器上路径难找；也不再允许只写一句话代替视频），任务 ID 不再固定 `g1d_` 前缀（任务不一定用 G1-D 完成），给 coding agent 的任务文本不再写死「G1-D 任务」。服务端：`PUT` 一个不存在的 `<slug>@v1` 新建草稿基准；`/api/info` 给出 `env_cfgs`。
- **GPU**：5090-2 的 8 张卡都被别人占满，探针和采集在 5090-4 `/data/robodojo-runs/pour-half-20261101/`（它的共享库是旧的，Room/real_scene3、杯子、布局从 5090-2 拷进运行目录 `Assets/`）。
- **采集（第 1 轮）**：5090-4 `run_batch.py`（`output/datagen/r1`，候选 seed 600 切成 611–622，6 卡 × 2 进程，revision `0f8bb2e`，11-01 01:39–03:02）：140 回合 113 合格（80.7%；9 回合开局就有豆子在源杯外，18 回合专家没倒好）。`export.py` 导出 100 回合 `g1d_lab_pour_half_cup_red_beans_eps380_100`（LeRobot v3，55016 帧，3.8 GB），`audit.py` 通过（装到容量 44.7%–49.3%）。开环回放抽查 6 回合：手臂 ≤ 3.4e-3 rad，5/6 仍合格，豆子不能逐颗复现（目标杯里差 9–533 颗）。已登记 `registry.json`（`incomplete`：没上传 ModelScope / OSS），`real2sim/collections/g1d_pour_beans_half_cup-r1/result.json` 已 `r2s publish`，平台上这一轮「已完成」。
- **L0 测试基准** `pour_half@v1`（平台 DB，已启用）：一个条目 `g1d_pour_beans_half_cup` × `g1d_lab_beans_eps380` × seed 950 × 34 布局；孪生对齐勾了站位、摆放、起始姿态，物体没勾（灰杯没卷尺实测、豆量只有真机一半，写在孪生说明里）。脚本专家基线评测 `scripted-pour-half-v1-20261101`：eval client 进程内跑，34 个布局分 6 卡，33/34（97.1%，Wilson 95% 区间 85.1%–99.5%），失败的是布局 31（源杯在右侧最外，56% 进杯）；`real2sim/evals/scripted-pour-half-v1-20261101/result.json` 已发布，平台上「已完成」。
- **验证**：本机 `bash scripts/check.sh` 159 passed、5 skipped（PR #78；新增 `test_pour_half.py` 4 项、基准新建测试）；本机临时库浏览器走通新建基准、专家基线、轮次 env 配置候选；线上平台用 API 确认任务可运行、轮次和评测的结果都读到了（没在浏览器里登录线上平台看）。
- **剩余**：L0 布局、训练布局、灰杯 / 蓝杯 / 量杯的新编号和抬高桌面的房间只在 5090-4 运行目录，装进 5090-2 共享库要先征得同意（否则 5090-2 上跑不了这个基准）；数据集没上传；灰杯待卷尺实测；源杯豆量（~850 vs 真机 ~1740）是已知孪生差异；任务定义是 agent 代负责人确认锁定的，负责人可在平台复核。

### 登记任务改成「示例视频 + 名称」，定义由 coding agent 起草（2026-10-31，`chongzheng/platform-task-video`）

- **用户要求**：登记任务再精简，最好输入真机数采的示例视频，让用户尽量少写字。
- **向导**（两步）：①「视频与名称」：拖入示例视频（推荐，mp4 / mov / webm / mkv，单个 ≤ 2 GB）、中文名称、任务 ID（`g1d_` 前缀）、可选一句话说明；成功判据、用到的物体、指令语言 / 条数、用手、负责人、备注收进「更多（可选）」。没有视频时至少写一句话说明。② 确认。英文名称、物体角色、预计时长、脚本专家思路不再让用户填。
- **流程**：说明和成功判据都写了 → 登记即锁定（同以前）；否则登记不锁定，抽屉顶部是给 coding agent 的「起草定义」任务：看 `real2sim/tasks/<任务>/videos/` 写 `definition.json`（`name_en`、`definition`、`success`、`roles`、`hand`、`horizon_s`、`notes`）并 `r2s publish`；抽屉显示「定义草稿」，负责人或管理员点「确认定义并锁定」时服务端把草稿填进用户没写的字段（用户写的优先），然后锁定，抽屉的任务换成实现任务（带示例视频，脚本专家参照它）。没有草稿也没写全定义时锁定返回 409。采集轮次现在要求定义已锁定（或代码里的任务）。
- **服务端**：`POST /api/task-video?id=&name=`（只给已登记的任务，分块写盘，和场景网格共用 `stream_upload`）；`DELETE /api/photo` 也能删 `tasks/<任务>/videos/` 里的视频；`scan_tasks` 新增 `videos`、`definition_draft`；`registration.json` 新增 `object_hints`；`.mov` 可直接播放。`.gitignore` 排除 `real2sim/tasks/*/videos/`（视频只在平台状态目录）。
- **抽屉**：新增「真机示例视频」（播放、补传、删除）和「定义草稿」；「登记的定义」只列有值的项，可改字段只剩任务定义、成功判据、备注（旧登记填过的其他字段照常显示）。
- **验证**：本机 `bash scripts/check.sh origin/main` 145 passed、5 skipped；新增 `test_task_videos_and_draft`（未登记不能传、格式校验、文件名清洗、扫描、无草稿锁定 409、未锁定不能开轮次、确认时合并草稿且用户的字段优先、锁定后能开轮次、删除视频）；`node --check`。本机临时库浏览器：用 ffmpeg 生成的 3 s 视频走完向导、上传、抽屉里播放、模拟 agent 写 `definition.json` 后显示草稿、确认锁定后抽屉换成实现任务。测试文件已删。

### 搭积木任务 `g1d_build_block_pattern`（2026-10-31，`chongzheng/task-block-patterns`）

- **用户要求**（/goal）：用积木库的积木设计几个类似「推土机、小汽车、小狗」商品图那样的造型；桌上放一张印着图案的纸当视觉参考，指令「用积木搭出这个形状」；脚本专家从零散积木搭成图案；第一版全用原木色。
- **图案**（`scripts/objects/block_patterns.py`，只依赖 numpy，布局、纸卡、判据、专家都从这里读）：小房子（两块正方体 + 60 mm 长条 + 大三棱柱屋顶）、牌坊（两根高圆柱 + 90 mm 长条 + 半圆柱）、拱桥（拱形 + 两侧正方体 + 90 mm 长条 + 小三棱柱）。积木都是自然放置的姿态，只绕竖轴转；并排的积木留 10 mm。小汽车试过：立着的圆柱从正面看是长方形、当不了轮子，换成了牌坊。
- **任务**：`task/RoboDojo/tasks/g1d_build_block_pattern.py` + `config/…yml`（登记为 `task_inventory` 的 custom）。纸卡 `Rigid/block_pattern_card/0000N`（N = 图案编号）决定图案，积木标签 `block_<i>` 按图案的放置顺序。判据：`env/reward_manager/pattern_match.py`（新的 `is_pattern_built`，`func_parser` / `reward_manager` 只增不改）以图案里一块长条形积木定图案坐标系，逐块查相对位置（xy 15 mm、z 10 mm）、竖直（10°）、朝向（按形状对称性取模，15°），图案可以在桌上任意位置、任意朝向；再加两手松开（0.8）。指令中英文各三条同义句（「用积木搭出这个形状」/ "Build this shape with the blocks." 等）。步数上限 2700。
- **纸卡**：`scripts/objects/make_pattern_cards.py`，A6 横版 2 mm 卡纸，正面印图案正视图（木纹填充、描边、地面线），图案上方朝 +Y（正对机器人）；`check_object.py` 3/3 OK。
- **布局**（`scripts/g1d/build_asset.py` 的 `PATTERN_TASKS`，只给 `g1d` 办公室）：每个种子 12 个，布局编号 i 是第 i mod 3 个图案；纸卡在 (0, -0.26)，搭建区在 (0, -0.42)；积木散放在 |x| 0.10–0.19、y -0.53 – -0.37（15 mm 以下的扁平积木只放 y -0.45 – -0.37）。目标不在中线上的积木一定放在目标那一侧（放不下就整张布局重抽），中线上的放到已占面积小的一侧；朝向按它那一侧的手最好抓的角度 ±20°（`block_patterns.grip_yaw`）。
- **专家**（`scripts/g1d/scripted_demo.py` 的 `block_pattern_actions`，过 `Limiter`）：逐块从上方夹积木的 30 mm 厚度方向，放下时左手偏航 -90°、右手 +90°（手指沿图案纵深闭合，不碰左右邻块），叠放取下面积木的实测顶面，按已放积木的偏差修正落点；同一只手接着放下一块时直接去抓（不回初始位置），换手时放完的那只手在后台退到自己一侧的待命点（`PATTERN_ASIDE`：|x| 0.16、y -0.40、桌面上 12 cm），另一只手同时开始抓下一块（`Robot.send_aside` / `finish`，后台路径每个动作走一步）；`Robot.move` 可选每段等手到位（`settle`，只这个任务开）。`Robot.pick` 加了可选的 `across` / `prefer` / `period`，默认行为不变。
- **调通过程中的发现**（都写在代码常量注释里）：抓起后抬 15 cm 撞手腕俯仰极限，改 6 cm；探针（`block-patterns-20261031-193104/scripts/g1d/probe_yaw.py`）显示左手在搭建区只能用负偏航、在自己一侧散放区 ±75° 都行，±90° 的放置在 y -0.40 – -0.44 才在 3 cm 低处到位，所以搭建区从 -0.36 挪到 -0.42；笛卡尔回初始位置会卡在别扭构型，改关节空间；Limiter 下首段移动落后 9 cm、低处横扫把积木推走，加 settle；扁平积木的抓取探针（`probe_flat.py`）：60° 手指、指尖离桌 5–6 mm 才夹得住（压低到 -5 mm 反而三种都夹空，75°/90° 全失败）；拱桥正方体离长条端只有 2 mm 时上层会塌，改成 ±0.070；v13 拱桥 3/4，失败那次是目标在右侧的正方体被散放在左侧，左手跨中线放到 x 0.07 时跟踪误差涨到 41 mm、放偏 1 cm，长条和三棱柱跟着偏，于是改成上面的「放在目标那一侧」；放置前还按积木在手里的实际位置修正落点（`Robot.place` 的 `label`）。
- **验证**（`5090-2:/data/robodojo-runs/block-patterns-20261031-193104/`，office `g1d`，最终代码、重新生成的布局，v14）：脚本专家三个图案各 4 个布局全部搭成：小房子种子 0 布局 0/3/6/9、牌坊种子 1 布局 1/4/7/10、拱桥种子 2 布局 2/5/8/11，三份 `_result.json`（`eval_result/RoboDojo/g1d_build_block_pattern/scripted_demo/g1d/{0,1,2}_scripted/2026-10-31_23-09-16/`）都是 `success_rate` 1.0、`eval_time` 4，进程退出码 0；开局 / 结束画面在运行目录 `frames/v14/`。本机 `bash scripts/check.sh` 153 passed、5 skipped（新增 `test_block_patterns.py` 9 项：图案能立、判据对平移/旋转/对称件通过、偏 2 cm / 浮 2 cm / 转 30° / 倒下 / 互换都判失败、`SIZES` 和生成的积木一致）。
- **装库**：共享库新增 `Object/Blocks/Rigid/block_pattern_card/0000{0,1,2}` 和 `Eval_Layout/RoboDojo/g1d/{0,1,2}/g1d_build_block_pattern_*.json`（36 个），都是新文件，sha256 清单在运行目录 `install-patterns-sha256.txt`；布局 23:32 换成 v14 用的新版（旧版备份 `/data/robodojo-assets/backups/block-pattern-layouts-20261031-233243.tar.gz`，新版 sha256 在运行目录 `install-layouts-v14-sha256.txt`）；纸卡预览已 `r2s publish`，平台上归「积木库」（数据库备份 `state/backups/pattern-cards-20261031-214056.sqlite3`）。已 `r2s deploy 360bc1e`（PR #74 + 修复 #75），平台扫描到这个任务：custom、可运行、步数上限 2700，`g1d` 36 个布局，物体是 3 张图案卡和 8 种原木积木。
- **部署**：PR #74 合并（`6cb2c09`）后第一次 `r2s deploy` 没起来、自动切回 `5947f0c`：平台只用标准库，启动时 `import build_asset` 取场景表，而 `build_asset.py` 顶部导入了依赖 numpy 的 `block_patterns`。改成在 `block_pattern_layout` 里导入，`test_block_patterns.py` 加了「屏蔽 numpy 也能导入 build_asset」（对旧版失败、新版通过）；改后在服务器重新生成的 36 个布局和共享库逐个相同。
- **动作更连贯**（2026-11-01，`chongzheng/task-block-patterns-flow`，用户：每放一块都回初始位置太机械）：去掉每块之后的关节空间回初始位置，改成上面的「同手直接衔接、换手时另一只手后台退到待命点」。试过两种不行的：让换手时那只手在后台沿关节空间回初始位置，这条路径先把手甩到胸前，撞上正伸向左侧积木的另一只手（牌坊布局 4 稳定失败，单独对照：不并行就成功）；空手接近按 0.013 rad/步的转速拉长（那是拿着积木转动时的限速），回合反而长了 5%。验证（同一运行目录，v17）：三个图案各 4 个布局 12/12，`_result.json` 都是 `success_rate` 1.0、`eval_time` 4；平均每回合 1256 → 1103 步（小房子）、1276 → 1134（牌坊）、1598 → 1413（拱桥），短 11–12%。四视角视频：运行目录 `videos/*_4views_v17.mp4`。变基到 `98309d8`（主线改了 `env/` 的机器人 / 场景管理和 `scripted_demo.Arm`）后在同一运行目录各重跑一个布局：小房子 3、牌坊 4、拱桥 11 都成功（`success_rate` 1.0、`eval_time` 1）。
- **剩余**：只在办公室 `g1d` 有布局；纸卡上的图案还没有在真实打印件上核对；没跑策略评测；彩色变体版本（用户说「最开始的版本」全用原木色）留给下一版。

### 「登记任务」向导重排（2026-10-31，`chongzheng/platform-task-drawer`）

- **用户要求**：再优化任务登记的抽屉。
- **改动**（`index.html`，只动页面）：第 1 步拆成「登记方式」（分段按钮：新建 / 补登记代码里的任务，后者才显示任务下拉框）、「名称与编号」（任务 ID 一个输入框带固定前缀 `g1d_`，按英文名称自动生成，下面实时显示编号或冲突原因：平台已登记过 / 代码里已有）、「任务内容」（定义、成功判据）、「语言指令」、「执行与负责人」（三列）。第 2 步每个角色一张卡片，标题行放删除按钮；「实现要求」标为可选。新增第 3 步「确认」：汇总定义和物体角色，每段可「修改」跳回，提醒登记后锁定，按钮改为「确认登记并锁定」。从「补登记」切回「新建」时清掉从代码任务带出的角色。删掉没用的 `addExtra` / `EXTRA_PRESETS`；访客隐藏的操作加上 `lockTask`、`forkBench`。
- **验证**：本机 `bash scripts/check.sh origin/main` 144 passed、5 skipped；`node --check`。本机临时库浏览器：三步截图核对、自动生成 ID、两种编号冲突提示、补登记带出角色和切回清空、提交后锁定。测试写出的 `real2sim/tasks/` 目录已删。

### 任务定义与数据采集分开，采集按轮次（2026-10-31，`chongzheng/platform-task-rounds`）

- **起因**（用户）：任务定义是采集和评测的前置，录入后一般不变；采集分多轮（类似 RSI 每一轮）；评测按测试基准的版本更新。用户选定：定义确认后锁定，管理员可解锁并留修改记录；泛化全部放到每轮采集（定义只写目标、判据、物体角色）；轮次既可在平台提交给 agent，也可由 agent 跑 RSI 时自动同步。
- **任务定义**（原「任务采集」页改名，tab 仍是 `#tasks`）：登记向导只剩两步（定义、物体角色 + 默认物体 + 实现要求），不再收候选物体、干扰物、场景、泛化档位和合格回合目标。新登记自动 `locked: true`；改定义（`reg`）在锁定时 409；`lock_action: unlock` 只限仿真平台管理员且要写原因，解锁后改动记 `edit`，管理员或负责人 `lock` 再锁；全部写进 `lock_history` 和 `registration.json`。锁定的定义只有管理员能删除登记。代码里的任务（没有平台登记）显示「代码」，改定义走 PR。之前登记的（如 `g1d_pour_beans_any_cups`）没有 `locked`，显示「可修改」，需要负责人确认锁定；它们旧的泛化方案在抽屉里留作参考，实现任务文本仍按旧方案输出。任务抽屉去掉了「分级泛化评测集」（归测试基准），新增「采集轮次」「测试基准」两块。
- **数据采集**（新 kind `collection`，id `<任务>-r<n>`，目录 `real2sim/collections/<id>/`）：平台提交写 `request.json`（来源、目标合格回合、每个角色的候选物体、干扰物、场景、五个维度到 L2 的档位和范围），抽屉里有给 coding agent 的采集任务文本；agent 自己跑的轮次写 `round.json`（同字段），平台只读、不能从平台删；结果都写 `result.json`（`attempts`、`accepted`、`expert_success_rate`、`dataset`、`location`、`layouts`、`issues`）。任务的合格回合 = 平台质检通过的回合 + 各轮 `accepted`，目标 = 各轮目标之和。RSI 的轮次由裁判在审计后同步，只发轮次、来源、目标、合格数和数据集名（规则 3：平台对评测方可见），写进了 `rsi/AGENTS.md` 5.3；格式在 `scripts/datagen/SKILL.md`「数据采集轮次」。
- **验证**：本机 `bash scripts/check.sh origin/main`（uv、ruff 0.11.7）144 passed、5 skipped；新增 `test_task_lock_and_rounds`（登记即锁、锁定时改定义 409、非定义字段可改、解锁权限和原因、改动记录、负责人确认、代码任务不能锁、删除权限；轮次 id 校验、无定义的任务被拒、提交人不可伪造、`request.json`、代码任务也能开轮次、agent 同步的 `round.json` 扫描且不能从平台删、删除权限）；页面脚本 `node --check`。本机临时库浏览器：任务定义列表（定义列、轮次、基准、合格回合按轮次累计）、两步登记向导登记后锁定、锁定后字段只读和解锁按钮、提交一轮采集（编号自动、角色来自定义、场景和档位）、模拟一轮 agent 同步的 RSI 轮次（已完成 280/400）。测试写出的 `real2sim/collections/`、`real2sim/tasks/g1d_wipe_table/` 已删。没跑 GPU。

### 测试基准（2026-10-31，`chongzheng/platform-benchmarks`）

- **起因**（用户）：模型评测应基于「基准」而不是单个任务；基准 = 场景 + 一组任务（不一定采集）+ 布局，不同模型可以用不同基准。定义不进代码，存平台数据库，可修改、有 v1 / v2 版本；加权成功率（按布局数）和 macro 都记录、都展示；先落地之前测过的 EWAM 倒豆，要求 L0 孪生（机器人位置和距离与真机一致），再加一个积木试点。用户还指出基准和 OpenWAM 等模型无关，按任务命名。
- **模型**：`src/real2sim_platform/benchmarks.py`，数据库 kind `benchmark`，id `<slug>@v<n>`，不参与扫描。字段：名称、状态（草稿 / 启用 / 弃用）、级别、场景、描述、`jobs`（每条 task、env_cfg、seed、layouts、notes，同一任务 + env 配置不重复）、`twin`（站位、摆放、起始姿态、物体四项孪生检查）和说明。**已启用或弃用的版本不能改 `jobs`**（409），要改就「新建版本」（`POST /api/benchmark-fork`，复制为下一个版本号的草稿）；改基准、新建版本、删除只限仿真平台管理员。平台启动时给还没有任何版本的 slug 写默认 v1（`seed_defaults`），已有的不覆盖。
- **成绩**：页面按各评测 `result.json` 的 `runs` 算：每个条目找 task、env_cfg（有 seed 时也要一致）相同的一条，全部条目都有才上榜；加权 = Σ 成功率 × 回合数 / Σ 回合数，macro = 各条目成功率平均。提交时选了基准的评测只进该版本的榜；没选基准的老评测按条目匹配进榜（标注「按任务和 env 配置匹配」）。
- **和「模型评测」的衔接**：提交向导第 2 步可选启用中的基准（基准抽屉里「用它提交评测」直接带上），选了就不用选任务、等级、布局数；服务端把该版本的 `jobs` 复制进 `reg.benchmark_jobs`，写进 `request.json`，coding agent 的任务文本按条目列 env 配置、seed、布局数，并要求 `result.json` 每个条目一条 run。
- **默认基准**：
  - `pour_beans@v1` 倒豆：`g1d_pour_beans_cup_or_mug` × `g1d_shenzhen_lab_beans_collect` × seed 900 × 50，和 10-22 EWAM / OpenWAM / π0.5 深圳倒豆评测同一批布局，13 条已有评测直接上榜（OpenWAM step3000-c096 80%、EWAM 2kRobot15w step20000 47%、π0.5 0%）。seed 900 的布局只在 `5090-2:/data/robodojo-runs/sz-cupmug-eval-20261022/` 运行目录的 Assets 里，共享库没有。
  - `blocks@v1` 积木：深圳实验室 `g1d_shenzhen_lab` seed 0 的 `g1d_stack_blocks`（55 个布局）+ `g1d_general_pickup`（34 个），共享库里有，还没有评测。
- **L0 孪生没达到**（四项孪生检查都是未通过，页面显示「L0（孪生待对齐）」）：深圳站位没实测（`g1d_shenzhen_lab` 根节点 y=-0.73 是估计），seed 900 是随机摆位加 2–5 个干扰物，起始姿态是仿真默认。要和真机一致，需要现场卷尺量桌沿到根节点、横向偏移，用头部画面叠图；杯位和起始关节从真机回合首帧取（做法同上海 eps380 对齐）。做完生成对齐后的布局，作为 `pour_beans@v2`。积木的布局是 `build_asset.py` 从上游任务换算的，积木也还是 RoboDojo 官方积木。
- **验证**：本机 `bash scripts/check.sh origin/main`（uv 临时环境、ruff 0.11.7）143 passed、5 skipped；新增 `test_benchmarks`（默认写入一次、非管理员 403、启用版本改条目 409、新建版本、条目校验、版本号不可改、评测选草稿基准被拒、`request.json` 带条目、删除权限）；页面脚本 `node --check`。本机临时库浏览器：基准列表、倒豆榜单 13 条、积木抽屉、从基准打开评测向导（基准预选、跳过任务校验）。没跑 GPU。
- **部署**：合并进 `main` 后 `r2s deploy`；首次启动写入两个默认 v1。

### 压缩包移到 GitHub Release，同事的标定包解压入库（2026-10-31，`chongzheng/assets-g1d-archives`）

- **起因**（用户）：仓库里 G1-D 相关的大文件、压缩包怎么整理更好。盘点 `origin/main`：LFS 共 1.28 GB，其中 Aurora v3 交付 zip 一个就 907 MB（每次带 LFS 的 clone 都要下载）；根目录 3 个 zip（9.4 MB）是同事网页上传的，绕过了 `check.sh`，且不在 LFS 规则内；`scene3_pour_pack` 的 122 个 checklist 变体 `.usdc`（32 MB LFS）没有代码使用。用户选定：全部压缩包移到 Release、工具包 V2 解压成源码、标定 URDF 入库、Aurora 包也移、checklist 变体移到 Release、加防护检查。
- **Release**（私有仓库，权限同仓库；tag 指向各文件最初入库的提交）：`g1d-aurora-fusion-v3-20261024`、`g1d-calib-toolkit-20261019`、`g1d-calib-toolkit-20261026`、`g1d-calibrated-colored-20261026`、`scene3-pour-pack-checklist-assets`。登记表 `real2sim/ARCHIVES.md`（tag、SHA256、来源、仓库里的对应、下载校验命令）。5 个附件在 GitHub 上的 `digest` 都和原文件 SHA256 一致；按文档命令下载 `g1d-calib-toolkit-20261019` 校验通过。
- **入库**：工具包 V2 → `scripts/g1d/calib_toolkit/`（325 个文件，包内 `SHA256SUMS.txt` 324 项全部一致），从 ruff（`pyproject.toml`、`check.sh` 的 lint 过滤）和 pre-commit 中排除，保持同事原样；九华山标定版 URDF → `real2sim/robot/g1d_calibrated_colored/`（95 项校验一致；31 个网格与 `g1d_v4` 字节相同，LFS 按 oid 去重，不另占空间，所以没有改 URDF 的网格路径）。两个包是 Windows 打的：文件名 GBK、路径反斜杠、CRLF，`.gitattributes` 给两个目录设 `-text whitespace=cr-at-eol`。两者都**没有接入** `build_asset.py` 或任何流程。
- **移出 Git 树**：4 个 zip，`scene3_pour_pack/assets/{checklist,objects/checklist,objects/checklist_scene2}/`（`.gitignore` 了原路径，Release 包在 `real2sim/` 下解压即还原；`checklist_asset_manifest.json` 保留）。checklist 变体**不能重新生成**：`build_checklist_assets.py` 要读的 `scean3_50episode/`、`scean3_50-100episode/` 从没入库，5090-2 的 `/root/unitree_sim_isaaclab` 下也没有。删掉了 `.gitattributes` 里 Aurora zip 的专用 LFS 规则；引用改到 Release：`INTEGRATION.md` 恢复命令、`delivery/provenance.json`、`registry.json` 的 `source_archive`、两个本体的标定说明、README 目录与「新增或修改资产」规则。
- **防护**：`scripts/internal/check_large_files.py`（`check.sh` 调用，CI 也跑）：相对 base 新增或修改的压缩包，或 10 MB 以上的非 LFS 文件，直接失败。阈值取 10 MB 是因为办公室 `background.usda`（5.9 MB，文本）是合法的非 LFS 文件。
- **验证**：本机 `bash scripts/check.sh origin/main`（uv 临时环境、ruff 0.11.7，XPolicyLab 子模块已初始化、Aurora 冻结模型 LFS 已拉）143 passed、4 skipped、82 subtests；全部暂存后单独对新脚本跑 ruff check/format、`check_large_files.py`、`git diff --check` 都通过；手动造一个 zip 和一个 11 MB 非 LFS 文件，检查报错，LFS 下的同尺寸文件不报。没跑 GPU（只动了文件位置和文档）。
- **注意**：历史没改写。根目录 zip 仍在旧提交里，Aurora 的 907 MB LFS 对象也仍占着 GitHub 的 LFS 存储，按 GitHub 文档要删库重建才能真正释放；本次的收益是新 clone 不再下载。已有 worktree 里如果还有 `delivery/*.zip` 的本地副本，不会自动删除。

### 积木形状和颜色解耦（2026-10-31，`chongzheng/objects-block-colors`）

- **用户要求**：积木和颜色解耦，颜色作为变体。用户选的方案：固定调色板的颜色变体资产（名称带颜色），以后任务层还可以叠加运行时随机色；本体用原木色（带木纹）；调色板用商品图的 7 种。
- **资产**：11 种形状各一个类别（原来同类别里的两种尺寸拆开：`plank` / `short_plank`、`cylinder` / `short_cylinder`、`prism` / `small_prism`，另有 `tile`、`cuboid`、`cube`、`arch`、`half_cylinder`），每类 `00000` 原木色，`00001–00007` 依次是蓝、红、橙红、绿、黄、橙、粉，`metadata.json` 写 `variant_of: Rigid/<类别>/00000`，几何和质量与本体相同。**旧 id 的含义变了**：`plank/00001`、`cylinder/00001`、`prism/00001` 原来是 60 mm 长条、矮圆柱、小三棱柱，现在是对应本体的蓝色变体（还没有任务用这些 id）。
- **木纹**：`make_wood_blocks.py` 的 `wood_texture()` 程序生成可平铺的榉木纹（FFT 滤波噪声的色带和细纹，加按环绕方式画的短斑点），1024 px 对 60 mm；颜色 `WOOD` 按实验室原木拱形的照片对着渲染调了三轮。UV 是 faceVarying `st`：按面法向投影，木纹沿 X；圆柱侧面按柱面展开，绕一圈取整数个贴图周期，接缝连续。贴图打进 usdz（`textures/wood.png`），OmniPBR `diffuse_texture`。
- **名称**：大类 积木 / block；第一级只有形状（「长条积木 / 短条积木」「高圆柱积木 / 矮圆柱积木」「大三棱柱积木 / 小三棱柱积木」，同族不同尺寸不重名），第二级颜色 + 形状，第三级再加尺寸；`object_names.json` 共 199 条。运行时换色会让第二、三级的颜色不对，只有大类和第一级还准。
- **验证**（`5090-2:/data/robodojo-runs/block-colors-20261031-161253/`）：脚本自检通过，尺寸与目标差 ≤ 0.2 mm；`check_object.py` 88/88 OK。88 件一次开 88 个渲染相机会耗尽 RTX 描述符资源、卡在崩溃对话框上，改成每个类别一批、分到 6 张卡（运行目录的 `check_batches.sh`）。- **本机检查**：`bash scripts/check.sh` 142 passed、5 skipped；唯一失败的 `test_aurora_integration` 是新 worktree 里 aurora 网格的 LFS 没拉下来，`git lfs pull` 后单独重跑 6 passed。
- **共享库**：积木库里原来的 11 件先打包备份到 `/data/robodojo-assets/backups/blocks-before-colors-20261031-170147.tar.gz`，删掉后整体拷入 11 个类别 88 件，`diff -r` 与运行目录一致，264 个文件的 sha256 清单在运行目录 `install-sha256.txt`。回滚：删掉 `Object/Blocks/Rigid/wood_block_*`，解开备份，再 `r2s scan`。
- **平台**：`r2s publish` 了 88 件的 `preview/`（按类别 11 次，约 7 分钟，每次都重扫）；在线备份数据库 `state/backups/blocks-colors-20261031-171056.sqlite3` 后，管理员临时会话把 88 件写成 `library: blocks`、`twin: false`，更新「积木库」说明（脚本 `blocks_colors_platform.py`，结果 `blocks-colors-platform.json`）。回读：88 件都在库、77 件是变体、都有渲染和名称，没有写孪生 spec。新类别 `short_plank`、`short_cylinder`、`small_prism` 的「生成脚本」要等部署本分支后才识别。

### 积木单独成库（2026-10-31，`chongzheng/objects-block-library`）

- **用户要求**：积木不是实物孪生，不该放在「Real2Sim 实物孪生」里，单独做一个积木库。
- **代码**：`env/global_configs.py` 的 `OBJECT_LIBRARIES` 改成 `("Real2Sim", "Blocks", "RoboDojo")`，加载器、布局、平台扫描、编号分配都按这个顺序找（id 仍是 `<类型>/<类别>/<编号>`，各库不重复）；`make_wood_blocks.py` 默认写 `Assets/Object/Blocks/Rigid`；`test_server.py` 加了 Blocks 库物体的扫描断言（`library == "Blocks"`、生成脚本识别）。文档：README 第 4 步、`scripts/objects/SKILL.md`、`ASSETS.md`（积木移到单独一节「积木库」）、`server.py` docstring。
- **服务器**：[PR #67](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/67) 合并（`61e6cfc`）后 `r2s deploy 61e6cfc`（上一个 release `40e89b1`，两者之间的平台代码只多一处 RSI 页面相机配置名，回滚 `r2s rollback`）。共享库 `Object/Real2Sim/Rigid/wood_block_*` 用 `mv` 移到新建的 `Object/Blocks/Rigid/`（目录 uid 1008、775），33 个文件 sha256 前后一致（清单 `5090-2:/data/robodojo-runs/wood-blocks-20261031-152706/blocks-move-sha256.txt`），`Real2Sim` 里不再有积木。平台：先在线备份数据库到 `state/backups/blocks-library-20261031-155318.sqlite3`，管理员临时会话调 `PUT /api/items` 建资产库 `blocks`（积木库），11 件写 `library: blocks`、`twin: false`、`asset_origin: procedural`，`POST /api/scan`，用完 `end_session`（脚本和回读结果：同一运行目录的 `blocks_platform.py`、`blocks-platform.json`）。回滚：把这 8 个目录移回 `Real2Sim/Rigid/`，在平台上把 11 件的库改回、删掉 `blocks` 库。
- **验证**：本机 `bash scripts/check.sh` 142 passed、5 skipped、82 subtests；PR CI 通过。部署后回读：11 件都在 `blocks` 库，`in_library: true`，目录 `Object/Blocks/...`，生成脚本识别为 `make_wood_blocks.py`，没有写孪生 `spec.json`；release 里的 `object_dir` 找到积木在 Blocks、airpods 仍在 Real2Sim；页面 200、未登录 API 401。没开浏览器看页面（没有平台密码）。
- **注意**：`5090-2:/root/RoboDojo` 和旧运行目录里的代码副本还是两库的 `OBJECT_LIBRARIES`，在那里跑任务要先更新到 `61e6cfc` 之后，否则找不到积木。

### 彩色实木积木 11 件（2026-10-31，`chongzheng/objects-wooden-blocks`）

- **用户要求**：把商品图（`real2sim/objects/wood_blocks_product_20261031.jpg`，12 格里 11 种形状）里的积木都建出来并装进资产库。用户决定：没登记的按商品图标称尺寸建、标「估计」；平台上杨开元的三棱柱 / 拱形（以及数采组的正方体登记）不动，另起一族类别；验证通过就装共享库。
- **资产**：`Rigid/wood_block_{plank/00000,00001, tile, cuboid, cube, cylinder/00000,00001, arch, prism/00000,00001, half_cylinder}`，生成脚本 `scripts/objects/make_wood_blocks.py`（一族一个脚本）。截面拉伸，截面圆角 R1.5、端面圆角 R1.2（估计）；拱形是矩形减去落在底面的半圆（R = 高 − 拱顶厚），碰撞体是绕拱洞的 12 块楔形凸包，拱洞不封；其余各一个凸包，顶点都在平面上或离底面 ≥ 1.5 mm。三件有实测的沿用登记值：正方体 30 mm，大三棱柱直角边 40.24、厚 29.27 mm、20.1 g，拱形 60.10 × 29.72 × 30.04、拱顶厚 9.58 mm、24.6 g；其余质量 = 网格体积 × 这两块的平均密度 749 kg/m³。颜色取商品图（调深以抵消检查渲染的亮光），实验室实物颜色和商品图不一样（见 `ASSETS.md`）。名称大类都是 积木 / block，写在 `object_names.json`。
- **验证**（`5090-2:/data/robodojo-runs/wood-blocks-20261031-152706/`，GPU 0）：脚本自检（绕序、凸包 ≤ 64 点、面 ≤ 32 点、底面容差、拱洞不侵入、尺寸与目标差 ≤ 0.5 mm）通过；`check_object.py` 11/11 OK（倾角 0.00°、高度差 ≤ 0.1 mm）；`measurements_mm` 与目标差 ≤ 0.2 mm；`object_names.py check` 122 条通过；渲染图和商品图并排目视对照过。本机 `bash scripts/check.sh`（uv 临时环境、ruff 0.11.7）：变基到 `ea58126` 后 142 passed、5 skipped、82 subtests。没测抓取，没跑任务。
- **共享库**：8 个类别目录原本不存在，直接拷入 `Object/Real2Sim/Rigid/`（uid 1008、644/755），`diff -r` 一致，sha256 清单在运行目录的 `install-sha256.txt`；没有覆盖任何文件，所以没有备份；回滚就删这 8 个目录再 `r2s scan`。已 `r2s scan` 并 `r2s publish` 11 件的 `preview/`（`sim.png`、`check.json`），平台条目 `in_library: true`。平台的「生成脚本」一栏要等本分支合并并 `r2s deploy` 后才显示（平台按运行中的 release 扫 `scripts/objects/`）；`main` 上还有别人没部署的改动，本会话没有部署。
- **剩余**：9 件只有标称尺寸、质量是估计值，要在平台登记实测（卡尺、秤）后再改 `BLOCKS` 常量重建；小三棱柱的高、半圆柱的高是按形状推的；没有木纹贴图，摩擦用的是默认值。

### OpenWAM RSI 链路合并（2026-10-31，已整合）

- 已完成：把 `rsi-lerobot`、`rsi-release`、`rsi-openwam-start`、`rsi-exam-r1` 的已提交改动整合到最新主线。专家采集侧 `rsi-data-experts`、`x5-stack-bowls-loop` 不在本次范围。
- 文档冲突按当前主线结构整理，删除误入分支的 `.DS_Store`；GPU 选卡文档保留后续已验证的每路单卡隔离说明，移除相反的旧建议。
- 训练链包括 OpenWAM 官方/生成数据混合、LeRobot v3 输入、DLC 一轮驱动、finalize 目录修复；发布链包括按轮导出与审计；考试链包括分层试卷、封存探针、成绩单、账本、数据审计与 v0.11 布局复用豁免。
- 保留当前主线 HANDOFF 的结构和现有任务；分支历史交接记录可用各源分支提交查看，不把旧交接整份覆盖回来。原 worktree 的未提交改动保留原处，不自动纳入。下一步是整合专家采集侧；原发布工作区的改动需由原会话提交。
- 审计采用已提交的 v0.11 规则：支持 `--whole-layout`，官方评测集间整布局复用率达到 5% 的任务列入豁免并写入报告，保留资产、seed、验收与探索占比检查。
- 并行会话随后提交的 `e41a25f` 交接也已整合：LeRobot 读取器依赖 XPolicyLab fork 的 `chongzheng/openwam-robodojo-lerobot`（上游 PR #217），本次没有变更 XPolicyLab gitlink。启动/训练前要确认外部检出包含读取器与转换器修复。
- 外部会话报告：LeRobot 0.4.4 视频编码队列超时可能丢帧，第 1 轮旧导出已有案例，正在重导。来源为该会话 `e41a25f:HANDOFF.md`，本次没有复验；发布前需用修复后的转换器，逐回合检查视频帧数与表行数一致并抽查中间帧，不能只比首末帧。未运行任何发布/删除命令。
- 验证：四条分支整合后完整 `bash scripts/check.sh` 通过：142 passed、5 skipped、82 subtests passed；ruff/格式、任务清单、Node 22 catalog 检查通过，DLC 驱动 `bash -n` 通过。按用户要求未运行 GPU/训练/仿真任务，也未执行数据发布、删除或平台部署。


### 物体建模 prompt 加「泛化」一节（2026-10-31，`chongzheng/platform-prompt-variants`，未部署）

- **起因**（用户）：问 prompt 有没有变体相关内容。原来只把登记的 `gen` 原样塞进输入 JSON，加上标签、名称两节里各一句，变体怎么建全靠 Agent 自己读 SKILL，结果农夫山泉、东方树叶两族变体各做各的。
- **改动**：`object_registration.py` 新增 `generalization()`、`generalization_section()`，登记 `gen.count > 0` 或开了 `rt_color`/`rt_scale` 时才输出「泛化」：变体数量和编号（同类别后续空号、不覆盖）、同一脚本参数表、`variant_of`、`ASSETS.md` 标注；按登记列出允许变化和必须与本体一致的属性，逐条落实泛化要求；变体之间要一眼可区分但同类、任务可用（共用部件可互换，窄边 ≤ 80 mm）；估计值注明依据，标签用虚构品牌；每个变体单独检查加总览图；运行时随机不建资产、`color_parts`、改任务布局先问用户。照柔性协议的先例，版本号对这类登记加 `-gen-v1` 后缀，其余登记的确认不受影响。SKILL 第 8 步加总览图，`ASSET_WORKFLOW.md` 同步。
- **验证**：本机 `test_server.py` 15 passed（新增 `test_generalization_section_only_when_registered`），ruff 0.11.7 check/format、`git diff --check` 通过；用 `uvx`/`uv run` 临时环境，没跑完整 `scripts/check.sh`。没部署。

### 分支整理与收尾规则（2026-10-31）

- 操作前保存全部本地/origin 分支引用和 Git bundle；恢复位置与命令见 `docs/branch-housekeeping-20261031.md`。备份不含未提交文件和 LFS 实体，原目录全部保留。
- 本地分支 105 → 31（含整理分支），删除 57 个已完全合并的远程分支；37 个干净旧 worktree 在原 SHA detached，保留忽略的本地文件。未提交改动所在的分支与目录均未改动；主工作区 main 仍落后整理前 origin/main 314 提交，需要先处理原有改动才能快进。
- 整理了 21 条未合并分支的提交数与包含关系。RSI 祖先快照的本地冗余名已归档；保留有独立工作的分支，不自动合并仿真逻辑。开放草稿 PR #54 保留。
- `CLAUDE.md` 新增分支/worktree 收尾规则：从最新主线开始、合并后核验祖先再清分支、检查忽略文件、保留未提交工作、GitHub CLI 显式指定 origin 仓库。
- 验证：uv 临时 CPU 环境中 pytest **97 passed, 5 skipped, 82 subtests passed**；任务清单和 diff 空白检查通过。系统旧 Node 不支持 `node:assert/strict`，切到已有 Node 22 后 dataset catalog 检查通过。未跑 GPU（文档和 Git 引用整理）。
- 下一步：按清单审阅 RSI 末端分支间差异；由各任务处理 dirty worktree 后再移除其归档目录。此次仅文档/仓库管理，无功能行为改动，不写 Notion。


### 柔性物体生成与物理检查（2026-10-30，`yky666/objects-deformable-generation-checks`，[PR #53](https://github.com/Zheng-Chong/RoboRSR/pull/53)，10-31 合并进 `main`）

- 在最新主线上补充可选 Newton/Genie 进程桥、矩形布片与规则软块候选生成器、物理检查及RTX轨迹渲染；没有替换生产 SceneManager 或机器人任务。
- 沿用平台登记与确认后的 prompt；沿用主线 volume 体积软体类别。柔性提示词独立升级为 `real-object-v3-deformable-v2`，只使柔性旧确认失效；刚体确认版本保持。
- `reset_state` 检查初始位置/速度恢复；重放偏差改为 `diagnostics.replay`，不设通用1 mm门槛，平台独立展示。不宣称已修复此前 PhysX 表面接触分叉。
- 新演示：布片固定边下垂到球面；自由球撞击3 kPa候选软块。形变RMS峰值47.588/4.626 mm；软块最小J=0.6794，无翻转；接触关闭对照有差异，未检出溢出，60帧重放偏差0。
- 检查：scripts/check.sh 92 passed、4 skipped、82 subtests；独立Newton环境8项生成/桥接测试通过。原始报告与视频保留在隔离运行目录，预览通过r2s publish发布；生成结果不入Git或共享库。
- 入口：`real2sim/prototypes/deformable_assets/README.md`、`VALIDATION.md`。材料标定、完整自交/接缝和机器人操作仍待完成；agent仍需专门构建衣服/袋子/绳索拓扑，不能把原型计入已验收实物资产。

### GenieSim 公开桌面资产接入（2026-10-29，`codex/geniesim-assets`，[PR #48](https://github.com/Zheng-Chong/RoboRSR/pull/48)，10-31 合并进 `main`）

- 原始来源：ModelScope `agibot_world/GenieSimAssets`，固定 revision `f65609e1c2bb153947ca9eee2ae1dc7392cdf3b7`。许可按仓库 LICENSE / README 的 **CC BY-NC-SA 4.0**，不按网站 Apache 元数据处理。
- 原包在 `5090-2:/data/robodojo-assets/sources/agibot/geniesim-assets/`；下载 `objects/**`，6803 个 LFS 文件、15998074482 字节，逐文件 SHA-256 全通过。原包必须保留：生成的 `object.usdz` 是引用该固定 checkout 的适配层；移动原包后须重新转换。
- 1245 个源物体条目中选出 963 个无关节桌面候选（最长边 3–50 cm、最短边 ≥3 mm），转换成功 866 个。97 个静态排除：质量超范围 61、多质量需复核 32、缺依赖 3、实际 USD 尺寸超范围 1；另 282 个在选择阶段因尺寸、关节等排除。原始文件全部保留。
- 脚本 `scripts/objects/geniesim.py`：只解析 item.py 字面量，原始 USD 不改；米/Z-up/包围盒中心归一化放在刚体根节点下，保留源 USD 质量和摩擦并记录 JSON 冲突。大于 0.5 kg 的有效质量显式带 mass_cap，避免加载器截断。补 OBB 顶点、包围盒底部放置帧、英文名列表；不编造实测值或抓取/接触功能帧。
- 866 件逐件在 Isaac Sim 做三秒重力落地、正放判据（倾斜<5°、高度偏差<5mm、速度<0.01m/s）和白底渲染：**684 件通过、182 件待复核、0 个验证进程错误**。其中 169 件正放未通过、20 件渲染未通过，交集 7 件。苹果/球体的自然倾斜也会被严格正放判据拒绝，不直接等同模型损坏。未做抓取、容器装载、任务成功率或真机参数验收。
- 684 件已装共享库 `Assets/Object/RoboDojo/Rigid/geniesim_*/00000/`，保持独立命名空间；平台元数据镜像同步。866 件全部登记到数采平台 **AgiBot GenieSim**（library=`geniesim`），含预览和逐件 check.json；182 件没有装共享库，备注待复核，不标完整验收通过。API 回读数量及图片访问通过。
- 验证运行目录：`5090-2:/data/robodojo-runs/geniesim-validation-20261029/`，入口 `selection.json`、`converted/conversion.json`、`validation.json`、`platform-sync.json`，逐批日志在 `logs/`，原始下载校验在原包父目录 `geniesim-download-verification.json`。
- 代码验证：OpenUSD 专项 6 passed；当前主线集成 CPU 检查 91 passed、3 skipped、82 subtests passed，ruff 和 inventory 通过。分支基线 d14a164 的平台访客测试原有失败，集成验证采用已经在主线修复的 `2cf5b6d` server.py；本分支不重复修改该权限逻辑。本机无 pytest，验证在服务器隔离源码快照执行。
- `check_object.py` 加 --white-background，使用完整 physics（含摩擦和 mass_cap）与实际运行加载方式保持一致；白底预览拉开物体间距，避免邻居入镜。继承此前 `40742cf` 的物体图片完整显示补丁，防止统一部署后重新裁切方形图。
- 下一会话：从本分支合并/部署；新增任务先从 684 件基础通过项中挑选，再单独验证抓取、容器或任务判据。不要把 182 件待复核直接放入默认可用池，不要删除固定原包依赖。

### GenieSim 预览发白修复（2026-10-29，同一 PR）

- 用户指出酒罐和玻璃瓶像蒙了一层白膜。根因是 `check_object.py --white-background` 给 200 米地面设置了 `(10, 10, 10)` 自发光，同时开启 GI/反射；强发光地面进入物体反射，冲淡标签与瓶身。改成不自发光的白色漫反射地面，保留原有照明、源材质和物理参数。
- 相同罐/瓶关闭地面自发光前后实际 RTX 对比确认颜色恢复；预览重建使用 `--seconds 0` 保留源正放姿态，仅替换 `sim.png`，不把这次预览当成新的落地验收，不覆盖原 `check.json`、源文件或资产入库状态。
- 重建入口：原验证目录下 `rerender-neutral.py` 与 `rerender-neutral-retry.py`；旧图备份 `pre-emission-fix-previews/`。第一次并发重建 769 张，97 张因显存/空帧未替换，改用 8 件小批次并关闭 renderer multiGPU 后重试。
- 代码检查在服务器既有隔离快照通过：91 passed、3 skipped、82 subtests passed，Ruff/格式/inventory 通过；本机无 GPU，不执行本机 Isaac 验证。
- 最终 **866/866 张全部更新**，逐件核对平台图片 SHA-256 与新产物一致，866 个原验收 `check.json` 字节未改。最终汇总 `neutral-preview-complete.json`。水流模型确实透明，自动前景阈值未通过，人工检查可见水流与投影后仅更新预览，保留原失败验收，不虚报通过。
- 浏览器实际核对 AgiBot GenieSim 866 条、684 已入库、866 有预览；酒罐/瓶新图正常加载，完整 contain 显示。后续继续用不自发光白底；若重新做物理验收，仍需三秒落地流程，不能沿用仅预览的 `--seconds 0` 报告。

### 倒豆评测结果、深圳 500 条数据同步到数采平台（2026-10-28 23:2x，`chongzheng/platform-eval-showcase`，[PR #45](https://github.com/Zheng-Chong/RoboRSR/pull/45)，10-31 合并进 `main`）

- **用户要求**：把 OpenWAM、EWAM、pi0.5 的 G1-D 倒豆仿真评测放进平台「模型评测」，训练用的深圳 500 条数据放进「数据质检」并在「任务采集」里对上，用于给领导展示。
- **模型评测**：17 条记录，入库在 `real2sim/evals/<id>/{request.json,result.json}`，`request.json` 由平台接口生成（提交人种政）。数据来源是两个运行目录里逐回合的 `episode_*.json`，没有用手抄的汇总：
  - 深圳倒豆 `g1d_pour_beans_cup_or_mug`（seed 900，50 个布局，有效 49 个；每条两组：深圳 `g1d_shenzhen_lab_beans_collect`、办公室 `g1d_beans_collect`），`5090-2`/`5090-4:/data/robodojo-runs/sz-cupmug-eval-20261022/output/policy_eval/`：OpenWAM step1000/2000/3000（夹爪阈值 0.87）、step2000 加 0.96 或滞回夹爪、step3000 加 0.96；EWAM 2kRobot15w、3kHuman6w 各 step5000/20000；pi0.5 step9999（办公室只跑了 24 个）、step9999 加 0.96（中途停了，状态「已取消」）、step19999。
  - 办公室量杯 `g1d_pour_beans_measuring_cups`（10-20，20 个布局，带脚本专家对照），`5090-2:/data/robodojo-runs/openwam-eval-20261020/robodojo/output/policy_eval/`：OpenWAM step1000（原始动作、平滑后）、step2500、step3000（都平滑）。
  - `success_rate` 是严格验收；任务判据、按目标拆分、夹爪设置、结果目录也写在 `result.json` 的 runs 里，不过页面现在只显示严格成功率，其余字段写在摘要里。95% 区间用 Wilson 区间。深圳严格成功率最高的是 OpenWAM step3000 加 0.96（39/49），但换到办公室只有 3/49；EWAM 2kRobot15w step20000 23/49；pi0.5 全部是 0。
- **数据质检 / 任务采集**：`5090-2:/root/RoboDojo/eval_result/RoboDojo/g1d_pour_beans_cup_or_mug/g1d_shenzhen_pour_beans_cup_or_mug_500/g1d_shenzhen_lab_beans_collect/<seed>_train/datagen/`（18 个 seed 目录，452 MB，不入库）。按导出的 `collection_quality.json` 取 500 条，把原始 HDF5 里逐帧的 JPEG 用 `/usr/bin/ffmpeg` 编码成 H.264（三路相机，CRF 28）；`_result.json` 的 details 以 layout_id 为键，带指令、目标种类、豆数、帧数、原始文件路径。策略名用数据集名，不叫 `scripted_demo`，免得「专家可行性」一栏把只含合格回合的 500/500 当成成功率（实际采集 751 次合格 505 次）。一次性脚本和日志在 `5090-2:/data/robodojo-runs/platform-showcase-20261028/`（`datagen_to_eval_result.py`、`push_records.py`、`verify.py`）。
- **部署机操作**：先在线备份数据库到 `/root/RoboDojo/.cache/eval-showcase-20261028-232331/`，再用 `Store.open_session("chongzheng")` 开临时会话，PUT `/api/items?kind=evaluation`，POST `/api/scan`，最后 `end_session`。服务没重启。
- **页面改动**（用户反馈“模型评测下没有东西”）：评测列表默认筛选原来是「未完成」，这 17 条都是已完成或已取消，全被筛掉。`index.html` 把默认改成「全部」，一行；已直接拷到部署机（原文件备份在上面同一目录的 `index.html.before`，部署机这个文件此前和 `main` 一致），页面不缓存，刷新即生效。
- **验证**：从平台接口读回 17 条评测（状态和 runs 与运行目录一致）、500 个回合（全部成功、三路视频齐全、`eval_time ≥ 1`）；`/file` 取视频返回 206 和 `video/mp4`；抽了一帧三路画面看过。没开浏览器看页面（没有平台密码）。
- **没做的**：500 个回合质检状态仍是「待审」，所以任务卡片的「合格回合」是 0/500，要在「数据质检」里按策略筛出后批量通过（人工结论，不替人点）。这个任务在平台资产库镜像里没有布局，「评测布局」一栏显示待办；`5090-2` 共享库里这个任务的布局也没装。评测回合（`policy_eval`）只存了 json 和 npz，没有视频，所以没进质检；pi0.5 的几段失败视频在 `5090-2:/data/robodojo-runs/pi05-g1d-eval-20261026/videos/`。
- **回滚**：删 `real2sim/evals/` 下这 17 个目录和上面那个 `eval_result` 子目录，把备份库拷回，然后扫描。

### 数据集本地全量扫描（2026-10-30 22:4x 起，10-31 起在 dsw-1 后台进行中）

- **10-31 早上改动**（用户：OSS 并发读写不能超过 8；改在 dsw-1 统计）：dsw-4 上两条队列一共开了 36 个读进程，超了限制，而且 lingbot 最后 8 个包从 23:36 起卡住（OSS 读挂起），已全部停掉。现在只在 **dsw-1**（184 核、无 GPU、同一个 OSS 挂载）跑一条队列 `queue_dsw1.sh`：6 个读进程，其余留给写结果；两遍，第二遍重试失败的。`ds_scan.py` 加了卡住检测（20 分钟没有新成员就杀掉解压进程，记 `.failed`，不算完成）；HDF5 每个 `traj_N` / `data/demo_N` 各算一条（RoboFAC 一个文件 60 条，之前按文件算少了，在重扫）。`ds_report.py` 的“完成”改为：队列脚本里这个数据集的所有部分（散文件、压缩包、视频）都有结束标记、没有 `.failed`、不在已知缺口里（BiPlay 的 TFRecord）。队列脚本和日志都放在 `/mnt/data/datasets/_stats/_logs/`；dsw-1 的日志在 `/root/dsw1_queue.log`，同步时拷过去。
- **10-31 09:1x 已发布**（已知时长 14691 → 16862 h）：10Kh-RealOmni 102170 条 / 1857.4 h（每个 mcap 的首尾时间戳）、InternData-fractal 63595 / 255.5 h、ViFailback 5202 / 14.41 h（和发布方 info.json 一致）、libero_fail 19500 / 42.3 h、LET 55 个 bag / 0.71 h、maniskill-fail 4950 / 5.9 h；tracker-pov 13451 段 / 1267.7 h 和 VITRA-1M 1222918 条（和发布方数字完全一致）只写原记录（视频 / 人类数据）。RoboFAC、lingbot、RoboMIND v1.0 显示「进行中」，不计入。

- **用户要求**：需要解压的数据集解压并统计，大的开后台慢慢完备。剩下 37 组「压缩分片 / 非标准格式」合计约 147 TB（dsw-4 `/mnt/data/datasets`，ossfs）。决定：不整份解压落盘（会翻倍占用），**按流解压**逐成员统计，只把 LeRobot `meta/*.json(l)`、每包文件清单存到 `/mnt/data/datasets/_stats/<数据集>/`，数据集目录本身不写。
- **脚本**（`scripts/datasets/`，在 dsw-4 上是 `/root/ds_scan.py`、`/root/ds_report.py`）：`ds_scan.py archive|dir` 每个压缩包或每 500 个文件一个单元、结果一个 JSON，重跑跳过已完成；parquet 读行数和时间戳，HDF5 成员临时落到 `/root/scan_tmp` 读形状后删除，每包抽 3 个 MP4 读 fps，mcap / ROS bag 读首尾时间戳。`ds_report.py` 汇总成 `summary.json`；`ds_apply.py` 写进盘点（只有扫完的才计入；机器人轨迹计 Episode 和时长，人类视频只计时长，导航 / 动捕 / 点追踪只写原记录；说明写在可替换的 `【本地扫描 …】` 块里，每次同步重算）；`ds_sync.sh` 在能同时连 dsw-4 和 5090-2 的机器上跑：汇总 → 写盘点 → `test_dataset_catalog.cjs` 校验 → `r2s publish`。
- **两条队列**（dsw-4，`nice 15` + `ionice idle`，日志 `/root/scan_queue_{a,b}.log`，脚本同目录 `queue_unpacked.sh` / `queue_archives.sh`）：A 是已解开但没统计过的（maniskill-fail、libero_fail、RoboFAC、ViFailback、fractal、LET、RoboMIND 散 HDF5、BiPlay HDF5、tracker-pov 13451 个 MP4、10Kh 102170 个 mcap）；B 是压缩包，从小到大（LIBERO-plus、RoboCasa、VITRA、VLAC-Cut-Benchmark、lingbot 1.6 TB、VLAC-FullData 0.95 TB、RDT 0.7 TB 单流、RoboMIND v1.0 11.8 TB、AgiBotWorld2026 9.4 TB，然后是导航 / 人体动作 / 点追踪）。单流约 130 MB/s（lingbot 一包：141 条、75006 帧，和包内 `info.json` 完全一致）。
- **已发布**（22:5x）：maniskill-fail 4950 条 / 5.91 h（HDF5 帧数 ÷ 视频 30 fps）；LIBERO-plus、RoboCasa 的本地压缩包只有场景 / 模型资产，状态改成「仅资产（非轨迹）」。
- **没做**：RoboMIND2.0（92 TB，还在普查目录）、BiPlay 的 TFRecord、OmniWorld 子集（在 `InternRobotics/OmniWorld-*`）、tracker-pov 的两个 parquet 元数据。5090-2 连不到 dsw-4，定时同步跑在本机（Mac 睡眠就停），重跑：`sh scripts/datasets/ds_sync.sh`。

### 物体名称：大类 + 3 级（2026-10-30 16:5x–17:3x，`chongzheng/objects-name-levels`）

- **用户要求**：每个物体和它的变体有 3 个从简到详的名称，再加一个大类名称；把平台上已经完备的物体都更新，平台上也要显示这个泛化名称（大类）。起因是用户发现平台物体名字大量重复（2251 件里 34 个名字被 215 件共用，61 件没名字，`Rigid/block/00005–00019` 自动名是 "smartwatch"），这些不是本次范围，没改。
- **格式**（取代 10-29 的 5–6 级）：`description.json` 的 `names` 是 `{"category": {"en": "cup", "zh": "杯子"}, "en": [3], "zh": [3]}`。3 级是：类别名（金属杯）→ 加上同族里区分它的属性（上宽下窄的铝杯）→ 全表唯一的完整短语。`object_names.py check` 要求有大类、正好 3 个、大类不和名称重复也不比第一级长、按长度不减、措辞（无冠词、位置、比较级）、第三级全表唯一。旧条目机械转换：第 1 个 → 大类，第 2、4、末个 → 3 级（第 4 个是带区分属性的那级）；裁纸刀 4 件的中间级原来相同，改成按挂孔边框颜色区分（这一族换色时保留边框色）。
- **新写的 29 件**：完备但 10-29 之后才做的纸杯 `Clutter/paper_cup/00000–00006`（柔性版 `Dynamic/paper_cup/00000` 写成别名）、塑料瓶 `Clutter/plastic_bottle/00013–00019`（加 `Articulation` 别名）、篮子 `Rigid/basket/00000–00013`。依据共享库里的 caption 和描述；这三族没开 `rt_color`，名称里可以写颜色。篮子 `00000、00002–00007` 原来有同事生成脚本写的 5 级名称（有 "perforated perforated" 这类重复），已覆盖。名称表共 111 条（含 21 条别名）。
- **运行时**（向后兼容）：`layout_manager.get_label_descriptions` 返回 `[大类, *3 级]`；没有 `category` 的旧格式原样返回，没有 `names` 仍用 `description`。`desc_manager` 照旧跳过同一句里两个物体共有的名称（两只量杯只剩第 2、3 级）。
- **平台**：`scan_objects` 把 `description.json` 的 `names` 放进 `auto.names`（不影响审核签名）。物体卡片和列表在 id 下显示「大类 杯子 · 金属杯」，搜索也匹配这些名称；详情「基本信息」后加「指令名称」一节，一张表列本体和全部变体的大类、简、中、详（中文在上、英文在下），旧格式整行显示，没写名称的标「还没有指令名称」；官方资产没有名称时不显示这一节。建模 prompt 的「指令名称」一节按新格式改了，版本号仍是 `real-object-v3`（只改了说明文字，已确认的登记不用重新确认）。
- **共享库**（用户这次要求更新完备物体）：`5090-2:/data/robodojo-assets/Assets/Object/Real2Sim` 下名称表里有的 95 件写入（83 件完备里在库的，加 20 个关节瓶子；量杯 `00000/00001`、马克杯 6 件不在库）。这 95 个文件都和 `scenes-complete-20261030`、`scenes-overlay-baseline-20261030` 两个隔离目录硬链接，所以每个都写成新文件再替换（保留 uid 1008 和原权限 644/664），隔离目录里的副本没变。备份 `/data/robodojo-assets/backups/description-before-name-levels-20261030-170527.tar.gz`，回滚就在 `Object/Real2Sim` 下解开它。
- **验证**：本机 `bash scripts/check.sh`（用 uv 临时装依赖、ruff 0.11.7）91 passed、1 skipped；`test_object_names.py` 改成新格式，`test_server.py` 加了 `auto.names` 的断言；页面脚本 `node --check`。本机临时平台（金属杯、篮子两族的真实 `description.json`）浏览器里看了卡片和详情的「指令名称」表。运行时取名函数从源码抽出来用假对象跑了新格式、旧格式、无名称三种。`5090-2`（隔离目录 `/data/robodojo-runs/name-levels-20261030-170527/`）：95 件和备份逐个对比只有 `names` 变了，`RoboDojo` 环境里 `load_desc_info` 回读 95/95 一致。没跑 Isaac 任务（任务里还没有用这些物体的 `<标签>` 占位符）。
- **部署**（10-30 17:1x）：[PR #60](https://github.com/Zheng-Chong/RoboRSR/pull/60) 合并（`2979935`），`r2s deploy 2979935`（上一个 release `8b2a527`，回滚 `r2s rollback`），`r2s scan` 后页面 200、未登录 401。线上 83 件完备物体审核状态不变，75 件带大类和名称；量杯 `00000/00001`、马克杯 `00000–00005` 这 8 件不在共享库、没有 `description.json`，详情里显示「还没有指令名称」，装库后 `apply` 再 `r2s scan` 就有。

### 修办公室、吧台的照片叠图（2026-10-30 11:3x–13:0x，`chongzheng/scenes-overlay-fix`）

- **用户要求**：平台上办公室、吧台的叠图不通过，修一下。用户选定：办公室按照片拟合结果改桌子，升降柱和 `g1d` 布局同步 +3.5 cm，Room 位置跟着调，验证后装库；吧台补标后联合重拟合。
- **办公室的原因**：先修了测量本身的一处疏漏（朝向相机的那一侧，轮廓是桌板下沿），结果几乎没变；真正的原因是桌子尺寸（1.20 × 0.62 × 0.68 m）是先验，与 SfM 相机下的照片不符，主要差在桌高。
- **办公室的改法**：
  - 新增 `real_scene1_office/fit_table.py`（取代上次的 `overlay_photos.py`）：用 SfM 相机，在 5 张手机照片上沿投影桌沿找图像边缘，拟合长、宽、桌面高和位姿，重新检测 4 轮，写 `fit_table.json`。结果：1.186 × 0.590 m，高 0.715 m；位姿 (−4 mm, −8 mm, −0.53°) 只作为叠图的投影参数，房间仍按 `ROOM_SHIFT` 设计摆放，不跟着转。
  - 15 帧视频不参与拟合，用作样本外验证。只计入桌面中心落在画面内的帧，共 7 帧，最大 4.0 px；原先验在同样这些帧上是 10.8–15 px。v0040 只拍到桌子一端、端面在阴影里，测到的是桌面上沿而不是轮廓（8 px），不计入。
  - `build_scene.py` 的 `TABLE` 改为拟合值；`build_asset.py` 里 `g1d`、`g1d_mobile`、`g1d_aurora_lite_ws` 的 Room 位置从 y −0.29 改为 −0.305，让桌沿保持在 −0.60；三个机器人配置的升降柱各 0.0175（保持「升降柱 = 桌高 − 0.68」，其他场景不变，注释改成相对 0.68 m）；`test_scenes.py` 头部相机期望高度 1.281 → 1.316。
  - `scene.usda` 里 5 个桌面物体的 z 跟着变了，所以平台模型签名变了，办公室退回「待审核」，需要管理员重新审核。
- **吧台没修**：
  - 试过台面前沿倾斜（拟合出来约等于 0）、单张照片焦距和主点、径向畸变，photo.jpg 的台面误差仍有 6.7–8.2 px。
  - 只有把台面像素的权重提到 0.5 px 才能降到 5 px 以下，但这时台长从 2.432 m 拉到 2.575 m，板厚 6.3 → 7.4 cm，架子误差 14 px，这是扭曲模型，没有采用。
  - 用板下沿的图像边缘独立测：photo 0.5–5.5 px（斜率不对），photo2 1.5–3 px，island_end 约 −6.5 px，island_left −3 ~ −9 px；island_front、island_right 的吧台被高吧台挡住。
  - 结论：台面只在 2 张照片里完整出现，而且这两张在吧台上本来就有 8 px 级别的矛盾。要补 3 张以上吧台正面照片（最好带 ChArUco 标定板），或卷尺量长、进深、高。原因写进了 `scene_spec.json` 的 `photo_overlay.blocker` 和平台备注。
- **Isaac**（`5090-2:/data/robodojo-runs/scenes-complete-20261030/`，GPU 7）：
  - 新桌子下 `g1d` 的 `g1d_general_pickup`、`g1d_stack_blocks` seed 0 都是 `success_rate` 1.0、`eval_time` 1；`g1d_pour_beans_cup_to_cup` seed 0 是 0.0。
  - 对照：改动前的代码加共享库（`/data/robodojo-runs/scenes-overlay-baseline-20261030/`，GPU 3）同样是 0.0，是这个 seed 原本就有的失败。
  - 照片机位渲染和封面都重新出了。
- **共享库**：
  - 备份：`/data/robodojo-assets/backups/backup-shared-room1-g1d-layouts-tablefit-20261030-125002.tgz`（`Room/real_scene1` 和 `Eval_Layout/RoboDojo/g1d`）。
  - `Room/real_scene1` 整目录替换，与工作树逐文件 sha256 一致。
  - `g1d` 的 574 个 G1-D 任务布局用一次性脚本平移：物体 z +0.035，`Room.default_pos` 改为 [0, −0.305, 0]，`table_height` 改为 0.715；和 `build_layouts` 用新桌高重新生成等价。不能直接重新生成，因为共享库缺 `measuring_cup/00001`。其余 8070 个 arx_x5 布局自带标准桌，没动。
  - 之后 `r2s scan`。共享库里没有 `g1d_mobile`、`g1d_aurora_lite_ws` 的布局。
- **平台**：`r2s publish` 改动的场景文件和办公室的 `preview/`（新封面、照片对比图、`scene.glb`）；办公室 `overlay_px` 4.0、`overlay_views` 7，两个场景都追加了备注。
- **验证**：本机 `bash scripts/check.sh` 91 passed、1 skipped；`check_scene.py` 31/31；`acceptance.py` 正常。
- **风险**：
  - 办公室尺寸仍是 SfM 尺度，不是卷尺实测；它是升降桌，0.715 m 是拍照时的高度。
  - 已发布的两批办公室数据是在 0.68 m 桌子、升降柱 0 的条件下采集的，登记表已注明。现在手臂相对桌面的可达范围不变，但相机离桌面近了 3.5 cm。

### 平台「完备」场景的验收五项（2026-10-30 10:0x–11:1x，`chongzheng/scenes-complete-steps`）

- **用户要求**：BanzhiFlywheel 仿真平台下已完备的场景，做完离线检查、灯光建模、叠图、Isaac 渲染验证和入资产库，并在平台上标完成。「完备」= 管理员审核通过、模型签名未变，当时是办公室 `real_scene1_office`、吧台 `real_scene2_counter`、上海实验室 `real_scene3_lab`、深圳实验室 `real_scene5_shenzhen_lab`。用户定的口径：没有机器人相机画面，叠图用手机照片和拟合相机，如实记录误差，< 5 px 且 ≥ 3 个视角才算通过；灯光在 RTX 下从照片机位渲染、和照片对色，对上了才勾；办公室新灯光也装共享库（已发布的两批办公室数据是旧灯光下采集的，登记表已注明）。
- **离线检查**：四个场景 `check_scene.py` 全部通过（31 / 26 / 24 / 28）。吧台原来唯一的失败项是检查本身过时：它按默认站位 y = −0.73 判断，而 `g1d_counter` 早就后移到 −0.80；改成按吧台实际站位和 Room 位置判断，不动模型。
- **照片叠图**：只看桌面角点和桌沿。上海、深圳、吧台用 `fit_photo.json` 的残差（相机就是用这些标注拟合的，属于样本内误差）；办公室的照片 / 视频帧只有 SfM 相机，新增 `real_scene1_office/overlay_photos.py`，沿投影桌沿的法线找图像边缘（样本外）。结果：上海 4 视角最大 2.8 px，深圳 5 视角最大 3.7 px，吧台桌面只出现在 2 张照片里、最大 9.1 px，办公室 5 视角最大 21 px（多数边偏 10–20 px）。记在 `scene_spec.json` 新增的 `photo_overlay` 字段；`overlay` 仍只留给机器人相机叠图，`acceptance.py` 不受影响。
- **RTX 照片对色**：`render_scenes.py --photos` 为每张照片建一台相机（取 `preview/photo_cameras.json`，由三个场景的 `preview.py` 写出；办公室直接读 SfM 相机，再加上 `ROOM_SHIFT`），输出「照片 | RTX」对比图 `preview/render/sim_photo_<照片>.jpg`，文件名排在 `sim.jpg` 之后，不影响封面。指标：整幅 CIELAB 中位数，对所有照片取平均，目标 |ΔL\*| ≤ 5、|Δb\*| ≤ 3。
  - 上海 45.8 / 照片 43.1、深圳 63.6 / 66.3，已达标，没改灯。
  - 吧台原来 44.2 / 56.5，偏暗：顶灯 6000 → 18000、5000 → 5500 K，穹顶光 150 → 450，之后 56.7 / 56.5，b\* 21.0 / 18.8。
  - 办公室原来 52.9 / 33.3，地毯近白、偏冷：太阳 3000 → 450 并调暖，窗户补光 400 / 250 → 60 / 37.5 并改成暖白，穹顶光保持 150、改为暖白，之后 37.5 / 33.3，b\* 1.0 / 4.0（正好在 3 的边界上）。穹顶光不能降：它也是窗洞里看到的天空，降到 37.5 时窗外变成褐色（左腕画面 L\* 从 48 掉到 17）。
  - 办公室机器人画面（`g1d` 拾取 seed 0，中位 L\*）：头部 47.5 → 31.4，第三人称 65.1 → 49.4，左腕 47.8 → 48.6。
  - 两个场景重建后只有 `usd/lights.usda` 变了，`scene.usda` 不变，所以模型签名和「完备」状态都没变；本机 OpenCV 重新编码的贴图、浮点级不同的 `usd/objects/` 已还原，`parts.json` 重新生成，与原来一致。
- **Isaac**：`5090-2` 隔离目录 `/data/robodojo-runs/scenes-complete-20261030/`（GPU 7；子模块软链接到 `office-beans-random-20261019`；`Assets/` 是共享库的硬链接副本，改动前先删链接再拷贝）。四个场景都跑了照片机位渲染；新灯光下 `g1d`、`g1d_counter` 的 `g1d_general_pickup` seed 0 都是 `success_rate` 1.0、`eval_time` 1，新 Room 下吧台的 `g1d_stack_blocks` 也是 1.0；办公室、吧台的封面重新渲染。灯光标定用的是临时脚本（本机 worktree `.cache/calib_lights.py`，不入库），在一个进程里按倍率缩放所有 UsdLux 灯并渲染。
- **共享库**：上海、深圳原本就和仓库逐文件一致。吧台库里还是 10-16 的旧版（没有岛台、客区、椅子预览），办公室换了灯。在隔离目录验证后，把 `Room/real_scene1`、`Room/real_scene2` 用 `rsync --delete` 整目录替换（写新 inode，别人硬链接的副本不受影响）。旧版备份在 `/data/robodojo-assets/backups/backup-shared-room12-relight-20261030-105847.tgz`。之后四个 Room 都和 worktree 逐文件 sha256 一致，然后 `r2s scan`。
  - `g1d_counter` 布局没有重新生成：当前代码生成要用到 `measuring_cup/00001`，共享库里没有，`build_layouts` 在隔离目录里中途退出，正是 SKILL 里警告的情况。桌高、Room 位置都没变，所以保留库里原来的 574 个布局。`g1d_counter_mobile` 布局和 `lounge_chair` 仍然不在共享库。
- **平台**：`r2s publish` 了改动的场景文件（`scene_spec.json`、`check_report.json`、`lights.usda`、脚本）和四个场景的 `preview/render/`。用第一个管理员的临时会话（同 `r2s scan` 的做法）PUT：`lighting`、`isaac`、`shared` 为 true，`overlay_px` / `overlay_views` 分别为办公室 21 / 5、吧台 9.1 / 2、上海 2.8 / 4、深圳 3.7 / 5，备注里追加一段说明（照片叠图不是机器人相机、对色结果和改动）。之后四个场景仍是「完备」。平台验收进度：上海、深圳只剩「尺寸实测」待办（深圳缺桌沿站位）；办公室、吧台的叠图显示不通过，尺寸实测待办。
- **验证**：本机 `bash scripts/check.sh` 91 passed、1 skipped；四个 `check_scene.py`；`acceptance.py` 能读新字段。没在浏览器里看平台页面，只用数据库核对了字段和审核状态。
- **风险**：照片对色受手机自动曝光和白平衡影响，只能作参考；办公室 b\* 刚好在边界上。灯光、Isaac 两项都没和真机头部画面比过。办公室新灯光让已发布的两批数据（旧灯光）在 `g1d` / `g1d_beans_collect` 下评估时画面会有偏移。

### 数据集：标签补色、管理员可改、权限按板块分开（2026-10-30 00:4x–01:0x，`chongzheng/platform-dataset-admin`，PR #52 已合并并部署）

- **用户要求**：数据集页有的类型标签没有底色；数据集应能由管理员在平台上修改；角色要细，仿真平台和数据集各有独立的管理员权限。
- **标签**：CSS 只给 `src-real/sim/ego` 配了色，盘点里的 `mixed`（真实 + 仿真）、`asset`（资产）、`unknown`（待确认）没有。补了青、绿、灰描边三种。
- **权限**（`server.py` `Store`，`users` 表加 `sim_admin`、`ds_admin` 两列，启动时自动加）：`admin` 列现在是系统管理员（管理账号，两个板块都是管理员）；仿真平台角色是 管理员（`sim_admin`）/ 成员 / 访客（`guest`），数据集角色是 管理员（`ds_admin`）/ 查看。`/api/me`、`/api/users` 返回的是生效权限（系统管理员的 `sim_admin`、`ds_admin` 恒为真）。原来所有 `user["admin"]` 的内容权限（审核、隐藏物体、批量删除、删场景 / 物体 / 回合 / 研究资产 / 资产库、删别人的评测）改成 `sim_admin`；成员管理只认 `admin`。账号接口用 `{admin, sim: admin|member|guest, datasets: admin|viewer}`，旧的 `role` 字段去掉了（只有本页面用）。仿真平台访客发写请求仍被统一拦下，只有 `kind=dataset` 的写请求放过，由数据集接口自己检查 `ds_admin`，所以「仿真平台访客 + 数据集管理员」可行。
  - **迁移**：线上原有管理员都变成系统管理员，权限不变；成员、访客在数据集都是查看。要拆成「只管仿真」的管理员，在成员管理里取消「系统管理员」（页面同时把两个板块设为管理员，权限不会掉），再按需把数据集改回查看。
- **数据集编辑**（新 kind `dataset`，只写平台数据库，不写文件）：一条记录只存管理员改过、和盘点不同的字段（名称、机构、链接、简介、统计口径、Episode / 时长 / 体量、各分类），PUT 整条替换（`Store.update(replace=True)`），字段白名单校验（`dataset_error`）。页面 `DS_TEMPLATES`（写死的公开目录）→ `DS_BASE`（盘点加载后）→ 叠加 `DS_EDITS` 得到 `DATASETS`。详情抽屉对数据集管理员有「编辑」「恢复盘点值」（删掉修改记录），工具栏有「新增数据集」（`custom: true` 的整条记录，可删）。统计数留空即沿用盘点值。盘点重新生成时组 `id` 要保持不变，否则旧修改失效（写进了 `DATASET_INVENTORY.md`）。没做版本级（`versions[]`）的编辑。
- **验证**：本机 uv 临时环境 `bash scripts/check.sh` 通过（91 passed、1 skipped，含新增的权限迁移、分板块权限、数据集校验 / 替换 / 删除测试，`test_dataset_catalog.cjs` 通过）。本机起临时实例（`/tmp` 数据库、造的 6 组盘点，测完删除）在浏览器里走通：系统管理员在成员管理里把账号设成「仿真平台访客 + 数据集管理员」；该账号在数据集页能编辑、恢复、新增，在物体页仍然只读（同步、登记按钮隐藏）；「仿真平台管理员 + 数据集查看」的账号看不到编辑和新增，接口返回 403，也进不了成员管理。六种类型标签在日间和夜间主题下都有底色。
- **合并时**：`main` 上新加的隐藏物体、批量删除两处权限也改成 `sim_admin`。
- **发布方声明值**（10-30 11:2x–11:4x，`chongzheng/platform-dataset-declared`）：剩下 57 组缺数的上网查（5 个子代理分批，只认数据集卡片、仓库 `meta/info.json`、论文 / 官方项目页，每条带链接和原文，禁止推算），42 组写入盘点组字段 `declared`（格式见 `DATASET_INVENTORY.md`）。跳过 15 组：查不到 6（arx carpet fold、film、PerAct2、GenmanipBench、AgiBotWorld2026、SynthVerse-Benchmark），计划发布值 ACE，第三方仓库 LIBERO-plus，对应关系是推断的 VLAC-Cut-FullData，按手册相乘且仓库要权限的 LET-ICRA2026，非轨迹的 RoboInter-VQA、MesaTask、REAL-Data、GAUGE、SynthVerse。页面只在本地值未知时显示，标「官方」（列表灰色斜体、卡片标签「官方 Episode / 官方时长」、抽屉「发布方声明 · 未本地核实」节含来源、原文、复核备注），不进 `selected*`、不计入顶部合计（仍是 14685 h）。复核时注意：几组的 URL 与目录登记的不同（发布方实际在 HF 或 GitCode）；10Kh-RealOmni 的 500 万 clips 与 13000 h 对不上；humanoid-everyday、MolmoAct2、RoboNet、LIBERO 等仓库值和论文值不一致时取了仓库值；OmniWorld 子集只是重标注的子集。查证结果原件在 `5090-2:/data/robodojo-runs/dataset-quickstats-20261030/declared_final.json`。[PR #57](https://github.com/Zheng-Chong/RoboRSR/pull/57) 已合并，10-30 11:4x `r2s deploy 6c1b56b`（上一个 release `5a8e312`），新盘点已 `r2s publish`（旧文件进 `state/backups/`）。13:0x 用户说线上看不到：日志显示 12:04 那次是部署前没刷新的旧页面；另外窄屏（截图 685 px）下列表的 Episode / 时长在第 4、5 列，被横向滚动挤出屏幕。列表改为 数据集 / 类型 / Episode / 时长 / 体量 在前，900 px 以下收起「形态 / 本体」「许可」，表格下加「官方」说明。
- **盘点补测**（10-30 10:2x–11:0x，用户选「只做本地快速实测」）：67 组缺 Episode 或时长，其中压缩分片 36 组（54.7 TB，tar 无索引，要流式读完才能数）、未下载 14 组、资产或仅样本 10 组不做；OpenAoE、ACE 是人类视频片段，按规则不计机器人 Episode。在 dsw-4 `/mnt/data/datasets`（ossfs）上只读元数据补了 4 组：InternData-BridgeV2 38545 条 / 76.32 h（parquet 时间戳 0.2 s）；RMBench 9.50 h、RoboTwin2.0 失败数据 25.98 h（HDF5 帧数 / 30，各抽 40 个同名视频确认 30 fps 且帧数一致）；RoboMemArena 计入 Episode 从 8700 改成 1100（`subtask_data` 7600 个文件和 `full_trajectory` 1100 条帧数完全相同，是切片），没有采样率，时长仍空。RoboNet 帧数在 235 GB TFRecord 里，没做。改的是 `selected*`、`hours` 和备注，原记录保留；`r2s publish` 发布，旧文件在 `state/backups/publish-20261030-110354/`，工作副本在 `5090-2:/data/robodojo-runs/dataset-quickstats-20261030/`。已知时长 14574 → 14685 h，缺口组 67 → 64。
- **部署**（10-30 10:1x，`r2s deploy 5a8e312`，上一个 release `d11da55`，回滚 `r2s rollback`）：`users` 表已加两列；13 个账号里原有 2 个管理员成为系统管理员，其余成员在数据集为查看；`/api/info` 未登录 401，日志无报错。还没给任何人单独分配仿真平台管理员或数据集管理员，要在成员管理里按人设。

### 湿巾袋实测研究资产（2026-10-30，liuxiaofan/objects-wipe-bag）

- 输入只读取自 `/data/r2s-platform/state/`；revision `13fbcc90080f426434b76059f60cf51ffa0631d4e1dbac275c8f89dda584d8d5`，三张照片校验一致。独立运行目录 `/data/robodojo-runs/wipe-bag-20261030`，最终资产 `ovl08/Rigid/wipe_bag/00000–00003`。
- `make_wipe_bag.py`：190×96.02×38 mm、240.2 g，独立翻盖与三块实拍贴图；三个颜色/粗糙度变体，形状尺寸质量继承。名称各语言各五条，apply/check 通过。FEM 工厂显式后端接入 Rigid ID；适配器复用已有研究实现并纳入此分支。
- 最终 native validation08、四次独立 reload08、replay08、mesh08、clamp08 均通过；CPU scripts/check.sh 通过（初始 LFS 指针已 materialize，保留失败日志）。定量结果、全部名称和 SHA 在 `real2sim/prototypes/wipe_bag_measured/REPORT.md` / `native_report.json`。
- 整包等效 FEM，未标定材料；翻盖随 bulk 变形，没有独立刚体/铰链物理；夹板代理有下方支撑，非机器人抓取。底面、反侧、开盖照片缺失，外观待审核。仅研究资产，未装共享库；后续补照片及独立翻盖/完整机器人场景验证。


### 裁纸刀本体和三个颜色变体（2026-10-30，codex/objects-paper-knife-00000）

- 隔离目录 `/data/robodojo-runs/paper-knife-20261029`，worktree基于origin/main；生成器 `make_paper_knife.py`，原生工厂接触验证 `check_paper_knife.py`。输入、四张原图、照片派生贴图、独立名称条目及REPORT/delivery_report已归档。
- 用户补测厚17.14 mm并指示继续；登记新revision `e249245a730f5980ca6d5b91285c3dad45f476e8a4ded6581e561aa9bbf0fdd4`。长度152.88、最大宽39.44、中间宽32.83 mm、58.9 g保持原实测。对话补测来源署名与原登记人区别记录，旧输入有备份。局部几何是照片拟合，非额外实测。
- 本体00000和颜色变体00001–00003；开放导轨、分段刀片、尾孔/压印保留，压印来自照片，独立label_blade_stamp；rt_color仅model，固定尾框颜色用于名称区分。各语言各5条，apply/check通过。
- 标准check_object四件OK；validation06原生部署项目工厂加载、质量、落地、尾孔/实体通道、推挡、夹持代理抬升/释放、复位均通过。夹持代理49.94 mm/50 mm，非机器人场景验证。相机为同侧近似、背/底面缺照片，摩擦/材料未标定。保持研究资产，未装共享库。
- scripts/check.sh 91 passed、1 skipped、82 subtests passed；首轮LFS指针问题通过git-lfs materialize解决，失败日志保留。没有把部署工作树其他会话的物理加载器改动纳入本分支；报告用源码SHA识别实际测试实现。
- 下一步：用户审核预览并补背面/底面照片；完整机器人场景抓取验证后再申请基础资产验收。共享库部署需要用户授权，届时只复制验证过的这4个ID并备份，不在共享库重新生成。

### 数采平台和 `5090-2` 工作区隔离（2026-10-29 23:xx 至 10-30 00:2x，`chongzheng/platform-isolation`，[PR #50](https://github.com/Zheng-Chong/RoboRSR/pull/50) 已合并，线上已切换）

- **起因**：平台从 `/root/RoboDojo` 起，那里同时是大家的工作区（218 个未提交改动），数据库、登记、照片也写在里面；部署靠 stash → ff → pop，10-29 11:42 的重启把别的会话未提交的 `server.py` 带上了线。所有人都是 root，靠权限拦不住。用户选定：登记以平台状态目录为准，定稿时写回 Git；先在隔离端口验证，再约时间切线上。
- **做法**（新增 `src/real2sim_platform/ops.sh`，装好后 `/usr/local/bin/r2s`；`server.py` 只在 `/api/info` 加 `data_root`）：
  - 代码：`/opt/r2s-platform/releases/<sha>/` 是 `git archive` 的副本，`chattr +i`，`current` 软链接指向在跑的那个；release 里的 `real2sim`、`output`、`.cache` 是指向状态目录的软链接，所以 `build_asset`、`appearance`、`rsi_profile` 这些按自身位置找 `real2sim/` 的模块也读写状态目录，平台代码不用改路径。
  - 状态：`/data/r2s-platform/state/`（`platform.sqlite3`、`platform.log`、`real2sim/`、`output/`、`cache/thumbs`、`backups/`）；设置 `/data/r2s-platform/platform.env`（端口、`R2S_ASSETS=/data/robodojo-assets/Assets`、`R2S_EVAL_ARGS=--eval-root /data/r2s-platform/state/eval_result`，11-03 前是 `/root/RoboDojo/eval_result`），隧道 `tunnel.env`（不入库）。
  - systemd `r2s-platform`（和可选的 `r2s-platform-tunnel`）取代 tmux：`ProtectSystem=strict`、`ProtectHome=read-only`、`ReadWritePaths=` 只有状态目录，`Restart=always`，开机自启。
  - `deploy SHA`：建 release，把上一个 release 到这个 release 之间 git 改过的 `real2sim/` 文件拷进状态目录（不含平台写的登记文件和 LFS 指针，替换的进 `backups/`），切换、重启；进程退出（NRestarts 变了）或 180 s 内 `/api/info` 不回 401 就切回去。`rollback` 只换代码。
  - `publish SRC DEST`：agent 的渲染、`check.json`、`result.json` 等进状态目录（DEST 限 `real2sim/`、`output/`；`spec.json`、`registration.json`、`appearance.json`、`randomization.json`、`request.json`、`modeling_prompt.md` 永远不被覆盖），替换的旧文件进 `backups/`，然后自动扫描。`export WORKTREE [PATH]` 把登记和 `reference/` 照片拷进 checkout 入库。`scan` 用第一个管理员的临时会话触发扫描。
  - 文档：`CLAUDE.md`、README 平台一节、`scripts/objects/SKILL.md`、`real2sim/scenes/SKILL.md`、`scripts/datagen/SKILL.md`、页面里给 coding agent 的任务文本，"同步到部署机"都改成 `r2s publish`，登记从状态目录读；共享库装好后不再刷新镜像，`r2s scan` 即可。
- **验证**（`5090-2` 隔离实例 `r2s-isotest`，端口 8766，目录 `/data/robodojo-runs/platform-isolation-20261029-225907/`，验证完已停用删除；线上 8765 没动）：
  - `init` 从 `/root/RoboDojo` 拷出 `real2sim/`（4541 个文件，`diff -rq` 无差异）、`output/`、数据库在线备份（物体 2220、13 个账号）。部署 6 s；扫描 2.6 s，直接读共享库：场景 10、任务 68、物体 2220、回合 507。
  - 服务进程里只有状态目录可写；共享库、`/root/RoboDojo`、`eval_result`、`/data/robodojo-runs`、`/etc`、release 只读（`nsenter` 进它的挂载命名空间测 `W_OK`）。root 在外面改 release：追加、`sed -i`、新建、删软链接都是 Operation not permitted。
  - 网页上传照片落在状态目录，删除正常。`publish`：`spec.json` 被跳过、单独发布被拒，第二次发布时旧 `check.json` 进了备份，越界 DEST 被拒。`export` 只带出登记和 `reference/`，没有 `preview/`。
  - `d346685` ↔ 新提交来回部署：112 个登记文件校验和不变，LFS 指针数不变，替换的 25 / 39 个文件进备份；`rollback` 和再前进各 3 s。故意坏掉的提交 6 s 内判定失败并切回，页面一直 200。
  - 本机：`test_server.py`（直接运行的部分）、`test_dataset_catalog.cjs`、页面脚本 `node --check`、`ruff check/format`（0.11.7）、`git diff --check`、`bash -n` 通过（本机没有 shellcheck）。`5090-2` 隔离目录在 RoboDojo 环境里跑 `scripts/check.sh` 的 pytest 部分 92 passed / 82 subtests、任务清单 `--check` 通过（同步时没带 `.git`，lint 那段在本机跑）。测试实例和测试分支已删除，线上进程（22:25 起）没动。
- **切换**（10-30 00:23，`62a9571` = PR #50 合并提交）：`tunnel.env` 从旧隧道脚本生成；`tmux kill-session -t r2s-platform` → `init /root/RoboDojo` → `install` → `deploy`，停机 00:23:24–00:23:35 共 11 s；旧 tmux 隧道先转到新服务（公网首页 200、未登录 401），再换成 systemd 隧道（4 s 内恢复）。没有 tmux 会话了，两个 unit 开机自启。
  - 切换后：扫描场景 10、任务 68、物体 2228（共享库比旧镜像多 8 个）、回合 507、评测 17；账号 13、材质 990；`data_root` = 状态目录，`assets_ok`；服务进程里只有状态目录可写，root 改 release 被拒。
  - 本体页从 8 个变 5 个：`aurora_lite`、`g1d_aurora_upper`、`ur5_official` 的配置文件只在部署机工作区（10-23 起未提交，`env/robot_manager/robot_config/`），release 里没有，所以不再算已接入；登记还在，研究资产从 15 变 17。要恢复就把那些文件提交进 `main` 再 `r2s deploy`。
  - 回退到旧方式：`systemctl disable --now r2s-platform r2s-platform-tunnel`，按 `.agent/ops.local.md` 重建两个 tmux 会话；旧数据库 `/root/RoboDojo/.cache/real2sim_platform.sqlite3` 停在 00:23，之后的新登记先 `r2s export /root/RoboDojo` 拷回，数据库用 `/data/r2s-platform/state/platform.sqlite3`。
- **AGENTS.md** 加了「Data Platform on `5090-2` (`r2s`)」：各目录谁写、`r2s` 都在 `5090-2` 上以 root 跑、读登记 / 发布产出 / 装库后扫描 / 部署的命令和例子。
- **风险**：切换后直接往 `/root/RoboDojo/real2sim` 放的渲染平台看不到，要 `r2s publish`；`/root/RoboDojo_assets` 镜像不再用，可以删；状态目录本身 root 仍能手改，靠文档约束；`rollback` 不回退状态目录，要回退数据用 `backups/`。

### Fluid/wuliangye 封面用上游五粮液瓶（2026-10-30 10:0x）

- `Fluid/wuliangye/00000` 是上游的通用粒子液体（材质 `Linen_Blue`，蓝色），名字来自上游 `pour_liquid_into_cup` 里装它的五粮液瓶 `Rigid/wuliangye/00000`（不透明白瓷瓶，不在我们平台上）；G1-D 两个倒水任务拿它当冷水壶 `pitcher/00002` 里的水（标签 `water`）。用户选封面用五粮液瓶：`render_model.py` 静态渲染瓶子，`r2s publish` 成 `state/real2sim/objects/Fluid/wuliangye/00000/preview/00_bottle.png`（文件名写明是瓶子）。
- 试过但没入库：把流体倒进容器静置后渲染（隔离目录 `/data/robodojo-runs/fluid-render-20261030/`）。冷水壶里液体正常（4872 粒子全在壶内，液面约 2.3 cm），但壶盖和把手出现黑斑，只在场景里有粒子系统时出现（空壶静态渲染正常），换 Fabric / GPU 管线 / 调高 RTX 折射反射次数都没消；透明塑料杯装不下（溢出），白水杯渲染全灰。以后要做流体封面先查这个黑斑。

### 登记场景可选上传网格文件；场景 prompt 加网格用法和照片精确建模（2026-10-30 09:5x）

- **用户要求**：登记场景除多角度照片外，可选上传网格文件（判断类型、设准入）；prompt 增加利用网格和按多角度照片精确建模的部分。
- **准入**（`server.MESH_SUFFIXES`，前端 `MESH_EXT` 同步）：`.glb .usdz .usd .usdc .usda .obj .fbx .ply .stl .e57 .zip`，单个 ≤ 2 GB（`MAX_MESH`）。不收 `.gltf`（带外部 bin / 贴图，单文件不完整，要打 zip），带贴图的 obj 也打 zip；ply / e57 覆盖点云和 3DGS。
- **服务端**：`POST /api/mesh?id=<scene>&name=` 只给已存在的场景目录，按 1 MB 分块写 `.part` 再改名（不整块读进内存），文件名清洗、重名加序号，错误返回中文 JSON；存 `real2sim/scenes/<id>/mesh/`（状态目录，智能体按 AGENTS.md 读登记时一起 rsync，不进仓库）。扫描给场景加 `auto.meshes`（路径、字节数）。`DELETE /api/photo` 也能删 `mesh/` 下的准入文件，只限场景目录。访客照旧不能写。
- **前端**：登记向导第一步照片下面加「网格文件 可选」投放区（格式不对、超 2 GB 当场提示），列出待传文件可移除，登记时照片之后上传；草稿保留 `NEW_MESHES`。场景抽屉「参考照片」下加「网格文件」段：列表（可下载）、上传、删除。
- **prompt**（`sceneBrief`）：输入里列网格文件和大小；新增「按多角度照片精确建模」（每张照片参与拟合、逐张看残差、按求出的位姿渲染叠图对比、外观和固定物逐张核对、照片矛盾的取舍）；有网格时再加「用网格文件」（核对单位 / 上方向 / 比例，与卷尺差 > 2 cm 先查原因、冲突以卷尺为准，作几何先验，不直接当仿真资产，点云只量位置尺寸，PLAN.md 记文件、sha256 和对齐变换）。数值阈值沿用 SKILL（卷尺 < 1 cm、叠图 < 5 px），没有另造。`real2sim/scenes/SKILL.md` 平台登记和建模两段同步写了网格。
- 验证：`test_server.py` 补了网格上传（中文和空格文件名清洗、`.gltf` 拒收、不存在的场景、照片接口不收 glb、扫描字段、删除）；浏览器里走了向导投放区（glb、大写 PLY 收下，gltf 提示）和临时场景的抽屉列表与 prompt，临时场景已删。

### 已建模物体可「隐藏」；批量操作栏改成浮动工具栏（2026-10-30 09:3x）

- **隐藏**（用户选的：已建模物体不删，只从平台拿掉，资产和代码不耦合也不动）：已建模（有生成脚本或已在资产库）、没有任务在用、没有变体的物体，管理员看到的按钮从禁用的「删除物体」变成「隐藏」；隐藏后详情顶部有说明、按钮变「取消隐藏」。服务端 `PUT /api/items` 带 `{"hidden": bool}` 走单独分支：只有管理员（403）、只能带这一个字段（400）、物体要存在（404），只写数据库，不重写 `spec.json`。前端 `live()` 排除隐藏的，所以导航计数、总览、待审核数、任务向导的物体选择都不含它；`variantsOf` 不含隐藏的变体；物体页有「已隐藏 N」开关，打开时只列隐藏的物体（变体不收进本体卡片）。为什么不做真删除：平台进程对共享资产库只读（PR #50 的沙箱），资产库改动要审批；用户考虑后先只做隐藏。
- **浮动工具栏**（用户反馈黑色操作栏难看、没贴底）：物体页勾选后的批量栏改成底部居中的浅色毛玻璃胶囊（`--glass` + 模糊 + `--shadow-3`，离底 28px，出现时上滑），左边数字徽标「3 已选」、待审核数，按钮去边框分组（通过 / 退回… | 负责人 + 指派 | ×）。原来 `.bulkbar` 写在 `.obj-bulk` 后面、同级优先级，把圆角、背景、内边距盖掉了，现在浮动规则用 `.bulkbar.obj-bulk`。质检页的批量栏（列表顶部）同样从黑底改成浅灰底。之后按用户反馈：「退回…」去掉省略号（被当成没显示全）；管理员多一个红色「删除」，只删选中里能删的（与单件删除同一套 `objDeleteBlocker`；一起选中的变体不算阻碍，先删变体再删本体），已建模、任务在用的跳过并在确认框里说明，提示可以「隐藏」；没有能删的时按钮禁用。浏览器里用两个临时登记加一个已建模物体核对过：删 2 跳 1，服务端也没了，已建模的留在选择里。
- 本机：`test_server.py` 补了隐藏接口的 403/400/404/往返；浏览器里用管理员走了一遍隐藏 → 列表和计数少一件（69 → 68）→「已隐藏 1」里能看到 → 取消隐藏恢复；勾选 3 件截图核对浮动栏位置（距底 28px）和样式。

### 柔性物体补模型图、登记种类；非孪生保存不再删手写 spec.json（2026-10-30 00:5x）

- **用户要求**：补上可变形纸杯的模型图；毛绒卡皮巴拉和 FEM 软块登记成实心软体。
- **新脚本 `scripts/objects/render_model.py`**：柔性资产不能按刚体加载，`check_object.py` 跑不了。它按 `check_object.py` 单件视图的地面、灯光、机位和 640×480 渲染，把 USD 引用进来按包围盒放到地面上，不步进仿真（静止形状），写 `preview/00_model.png`。在 `5090-2` 隔离目录 `/data/robodojo-runs/flex-model-render-20261030/` 用 GPU 0 渲染了 `Dynamic/paper_cup/00000`、`Dynamic/soft_block/00000`（包围盒 87.9×87.9×136、100³ mm，与 metadata 一致；目测与刚体纸杯 `sim.png` 风格一致），`r2s publish` 发布（只增不删，测试图都还在）。卡皮巴拉已有 `00_sim.png`，没重渲。`scripts/objects/SKILL.md` 和建模 prompt 的柔性段指向这个脚本。
- **登记种类**：照 `r2s scan` 的做法用首个管理员的临时会话调平台 `PUT /api/items`（只改 `deformable.family`，其余字段原样带回）：纸杯 `bag → shell`，卡皮巴拉、软块 `null → volume`；署名是「管理员」。扫描后纸杯、卡皮巴拉的柔性验收按新种类重算为待验收（多了「压缩与回弹」）。
- **发现的平台 bug（已修）**：`write_spec` 对非孪生物体一律删 `spec.json`，所以保存软块（`twin: false`，`asset_origin: simulation_reference`）时把杨开元手写的 `state/real2sim/objects/Dynamic/soft_block/00000/spec.json` 删了。数据库记录完整，页面不受影响；原文件还在 `/root/RoboDojo/real2sim/objects/Dynamic/soft_block/00000/spec.json`（工作区未入库）。修复：只删自己写的（带 `"twin": true`），手写的留着；`test_server.py` 补了这一条。状态目录里那份不恢复（用户 10-30 09:11 决定；数据库记录完整，平台不依赖它）。

### 物体资产：刚体 / 柔性筛选、柔性封面与形变测试分开（2026-10-30 00:4x）

- **用户问题**：实物孪生里的柔性物体要不要单独分出来；「可变形纸杯」的渲染图和其他展示图完全不一样。结论（用户选定）：不单独分库（库按来源分，柔性是物理属性），在物体页加「全部 / 刚体 / 柔性」筛选；柔性物体的封面只用模型图，测试图单独放；补两种柔性种类。可变形纸杯 `Dynamic/paper_cup/00000` 仍单独一张卡，种类由用户在平台上从误标的「布袋」改成「薄壳」（状态目录不手改）。
- **原因**：卡片封面取 `preview/` 第一张图。可变形纸杯 `preview/` 里只有挤压三联、挤压到回弹 8 格和 G1-D 抓取序列三张验证图，没有单件模型图；其他柔性条目的落地、悬垂、压缩图也和模型图混在一起。
- **判定柔性**：`server.py` 物体多了 `auto.sim_backend`（资产 `metadata.json` 的 `backend`，只有柔性生成脚本写：`isaac_physx_fem`、`isaac_physx_particle_cloth`、`isaac_physx_d6_rod`；在共享库里核对过，恰好是 8 个柔性条目，传送带和刚体没有）。前端 `isFlex` = 登记了柔性种类，或有 `sim_backend`，或类型是 `Garment`；`flexFamily` 没登记时按后端推断（FEM → 实心软体、粒子布料 → 布料、D6 → 绳）。`real_material_calibrated` 不能当判据：锤子、空气清新剂等刚体也有。
- **封面与测试图**：柔性物体文件名匹配 `FLEX_TEST`（drop、suspend、squeeze、compress、recover、grasp、reset、rest、sheet、bend、twist、hang、press、release）的图归「形变测试」图库（抽屉里「实物参考与模型」下方），其余才做封面、渲染大图和变体缩略图；只有测试图时封面退回实拍并标「缺模型渲染」。刚体不受影响。卡片和列表多一个「柔性 · 种类」标签。
- **柔性种类**：`deformables.FAMILIES` 加 `shell`（薄壳 / 纸杯纸盒）和 `volume`（实心软体 / 毛绒海绵），两者验收多一项 `compression_recovery`（压缩与回弹）；建模 prompt 的柔性段补了薄壳、实心软体的要求，并要求另出一张文件名含 model 的单件模型图、测试图文件名写明测试项。`test_deformables.py` 补了这两种。
- 本机浏览器用一个物体模拟可变形纸杯（FEM 后端、薄壳、只有三张测试图）核对：筛选「刚体 67 / 柔性 1」切换正确，卡片封面退回实拍并显示「缺模型渲染」「柔性 · 薄壳」，抽屉渲染区提示缺单件模型图、测试图进「形变测试」，种类下拉有薄壳和实心软体。

### 代码块改成浅色、prompt 高亮（2026-10-29 22:5x）

- **用户反馈**：物体的统一 prompt 是一大块黑底，很难看。`.code`（统一 prompt 和各处命令共用）改成 `--surface-2` 浅底 + 细边框 + `--text-2` 字色，复制按钮跟着改成白底小按钮；最高 360px，超出在块内滚动。夜间主题跟着 token 走。
- **建模 prompt 加了 Markdown 高亮**（用户要求）：`code(text, label, fmt)` 多了第三个参数，建模 prompt 传 `mdHighlight`，命令块仍用 `esc`。`mdHighlight` 逐行处理：`#` 标题、`-`/`1.` 列表符号、行内反引号代码，独占一行的 `{`…`}` 之间按 JSON 给键、字符串、数字、true/false/null 上色（GitHub 配色，`light-dark()` 适配夜间）。先在原文上匹配再逐段转义，所以不会切坏实体；去掉标签后的文本与原文一致，复制内容不变（浏览器里用含 `<b>&amp;` 的样例核对过）。
- **确认按钮挪位**（用户反馈位置不对）：`modelingPanel` 的确认按钮和确认状态放进表单下方同一行 `.toolbar`；已确认后按钮变成次级「重新确认」，prompt 前加小标题 `.sub-h`「统一建模 prompt」。浏览器里核对了待确认和已确认两种状态。

### 场景详情 3D 预览置顶、预览调节控件整理（2026-10-29 22:5x）

- **用户要求**：3D 预览放在抽屉最上面；调节场景（材质、灯光）的 UI 优化。
- **改动**（只有 `index.html`）：`sceneDrawerView` 把 3D 段放进 `top`，`drawerScene` 先放它，再放名称、所属场景 / 工况、审核和其余内容。`v3dControls` 改成卡片里两组（材质：三个表面的材质选择；灯光与桌高：亮度、色温、主光方向、桌高滑块，数值右对齐），滑块用主题色 `accent-color` 并去掉全局输入框的边框和最小高度；底部一行「设为固定设置」（主按钮）、「载入固定设置」、「复原」，说明文字放在按钮下面。本机用临时假模型路径核对了顺序和控件（本机没有 `scene.glb`）。

### 3D 预览打不开时带上浏览器给出的原因（2026-10-29 22:4x）

- **用户问**：同一个浏览器以前能看 3D，现在提示没有 WebGL，没 GPU 不也能渲染吗。浏览器已不再自动退回软件 WebGL，显卡路径一关（设置、黑名单，或本次会话里显卡进程崩溃过）three.js 就起不来；之前看到的「Error creating WebGL context」是同一个失败。`webglProblem()` 现在收集 `webglcontextcreationerror` 的 `statusMessage` 并显示在提示里，提示改为先建议完全退出浏览器重开、看 chrome://gpu。

### 不能删的物体，点「删除物体」会说明原因（2026-10-29 22:3x）

- **用户问**：删除物体为什么点不了。规则是 10-24 定的（`object_delete_blocker`）：任务在用、有泛化变体、已建模（有生成脚本或已在共享资产库）的物体都不能在平台删，要在仓库和共享库里删；线上 2216 件里只有 188 件（多为 geniesim）能删。原因以前只在悬停提示里，按钮是 `disabled`，点了没反应。现在按钮用 `aria-disabled` 显示为不可用，点击弹出不能删的原因。规则本身没改。

### 场景也有「待重建 → 待审核 → 完备」审核（2026-10-29 22:xx，`chongzheng/platform-scene-review`）

- **用户要求**：场景重建加一个和物体资产一样的审核机制。
- **服务端**：扫描给场景加 `auto.model_version`（孪生场景取 `usd/scene.usda` 的内容哈希，部署机 stash/pop 只改 mtime 不算重建；导入的场景取入口文件的大小 + mtime），`model_signature` 优先用它，所以 `review_state` 物体、场景共用。物体那段审核抽成 `Handler.verdict()`，场景复用：管理员才能审，退回要写原因，可撤回；工况变体（`source_scene` 指向已有场景）跟随源场景、单独审返回 409；场景列表和保存返回带 `review_state`。**场景审核只写平台数据库，不调用 `write_registration`**（它会在没标登记时删掉 `registration.json`），审核请求只能带审核字段。`test_scene_review` 覆盖上面各条和「只改 mtime 不算重建」。
- **前端**：`reviewPanel(d, kind)`、`reviewRecord(kind, id, action)` 物体和场景共用（文案按 `REVIEW_TEXT`）；场景页加「全部 / 待重建 / 待审核 / 完备」分段筛选和卡片状态，详情里有审核区（变体只写跟随源场景），管理员的「场景重建」导航有待审核角标。RoboDojo 自带基准场景不参与。
- **上线后**：已建好的孪生场景第一次都会是「待审核」，要管理员逐个审一遍。
- **验证**：`bash scripts/check.sh` 通过；本机浏览器走通退回（无原因被拦）→ 撤回 → 通过，角标随之减少，仓库文件没被改动。


### 场景工况变体并入源场景；3D 预览的 WebGL 提示（2026-10-29 22:xx）

- **起因**（用户）：场景页多了「茶水间吧台 / 办公室升降桌 · Benchmark桌面工况」两张卡；3D 预览报「Error creating WebGL context」却提示网络。
- **来源**：两张卡来自 10-29 16:06 的 benchmark 同步（从 `/root/robodojo-pro_benchmark` 同步 4 个任务、iPhone 和手机盒，记录在部署机 `real2sim/benchmark_sync/20261029T160621/`，署名「刘小凡授权同步」），是部署机上未提交的 `real2sim/scenes/g1d_benchmark_tabletop_{counter,office}/platform.json`，`source_scene` 指向吧台和办公室。平台把任何带 `platform.json` 的目录都当独立场景。
- **改动**（只有 `index.html`）：`source_scene` 指向另一个已有场景的条目算工况变体（`sceneSource`/`sceneVariants`），不单独出卡、不计入孪生场景数；源场景卡片显示「+N 工况」，详情里列出工况并可点开，工况详情写明所属场景。3D 预览先 `webglWorks()` 检测（临时上下文用完即释放），没有 WebGL 时说明是硬件加速 / GPU 问题、不再提示网络，也不去下载 three.js；加载中抛出的 WebGL 错误同样如此。关闭抽屉时本来就会 `dispose` + `forceContextLoss`，不是泄漏。
- **验证**：本机临时造一个带 `source_scene` 的场景目录（测完删除）核对卡片、+1 工况、双向链接和计数；把 `getContext` 换成返回 null 核对提示。

### 部署机上的平台未提交工作收进 `main`（2026-10-29 17:0x，`chongzheng/platform-inventory-materials`）

- **起因**（用户）：另一个 Codex 会话在 `5090-2` 部署目录里直接改平台（VS Code 远程，16:35 停），一直没提交；用户让我接管并整理进 `main`。
- **收进来的**（平台代码以部署机当时的文件为准，它最新）：数据集本地盘点（`index.html` 的 `applyDatasetInventory`，运行时经 `/file` 读不入库的 `output/dataset_inventory.json`，说明见 `src/real2sim_platform/DATASET_INVENTORY.md`）；材质按表面和场景限定（`scripts/scenes/appearance.py`、新文件 `real2sim/materials/surface_pools.json`、`server.py`）；柔性物体登记与验收契约（新文件 `src/real2sim_platform/deformables.py`、`object_registration.py` 的柔性专用验收段、建模协议 `real2sim/prototypes/softmimicgen/DEFORMABLE_MODELING.md`）；以及本会话加的数值单位换算（`fmtCount` 万/亿、`fmtHours`、`fmtGB` MB–PB，三位有效数字，精确值在悬停提示和抽屉里）。
- **从分支补的**：`codex/surface-material-pools` 的测试改动（`scripts/scenes/test_appearance.py`、`test_server.py`，部署机缺这两份才有 5 项失败）和 `real2sim/scenes/SKILL.md` 说明；`codex/sync-dataset-inventory` 的 `DATASET_INVENTORY.md`、`test_dataset_catalog.cjs`（加了单位换算断言，接进 `check.sh`，没有 node 时跳过）。新增 `test_deformables.py`（校验、失败即关闭的验收）。这两个分支的内容都已在这里，可以删；`z/platform-deformable-objects` 改的是仿真运行时（`env/scene_manager` 的 IsaacLab FEM 柔性物体），**没收**，等作者确认。
- **验证**：`bash scripts/check.sh` 90 passed、1 skipped（退出码 0）；`node test_dataset_catalog.cjs output/dataset_inventory.json` 用线上完整盘点（99 组、281 条）通过；ruff 只改了格式和两行过长的 prompt 文本。


### 办公室场景布局精简（2026-10-29 13:xx–14:3x，`chongzheng/scene-office-layout`，`f3da0c7` 已进 `main`、已部署、已装共享库）

- **用户要求**（看平台 3D 预览的俯视图）：不要窗外背景；东侧那张橙色办公桌（俯视图上方）靠墙；西南角两张桌子只留一张。
- **第二轮**（15:5x，用户："放置物体的桌子要挨着墙边的办公桌"）：任务桌是场景原点，机器人站位和所有布局都以它为准，所以不挪它，改成把整个房间（墙、家具、窗户补光的顶点和位置）在场景里平移 `ROOM_SHIFT` = (−0.84, 0, 0)（`build_scene.py` 的 `Layer(offset=...)`；平台工具都读网格原始顶点，不认父节点平移，所以直接烘焙进顶点）。`LAYOUT` 仍是照片测得的房间坐标，`build_params.json` 新增 `room_shift_unscaled`。任务桌到墙边办公桌 5.5 cm（和照片里两张桌的相对位置一样），任务桌在房间里等于往东挪了 0.84 m；`reference/cameras_scene.json` 的照片相机仍在房间坐标，叠图前要先平移。`check_scene.py` 31/31。 Isaac（`5090-2:/data/robodojo-runs/office-layout2-20261029-1602/`，GPU 2）：RTX 封面重渲，`g1d` seed 0 拾取、叠块 `success_rate` 1.0、`eval_time` 1，第三人称画面里机器人身后柜子和矮木架不碰；Open3D 预览同目录重渲。`0f985c7` 进 `main`，部署机 stash → ff → pop（只有 `HANDOFF.md` 重叠），备份 `.cache/ff-main-20261029-160710/`，`preview/` 旧版备份 `.cache/office-layout2-preview-before-20261029-160710/`，扫描后办公室 31/0；共享库 `Room/real_scene1` 再次整目录替换，上一版备份 `backups/backup-shared-room1-20261029-160726.tgz`（最初的旧版仍是 `-142552.tgz`）。
- **改动**（`real2sim/scenes/real_scene1_office/build_scene.py`）：删掉北窗、东窗外两块视频帧贴图背景板（`Exterior/*`、`exterior` 材质、`window_exterior.png`，也去掉了只给它用的 `no_shadow`），窗洞里现在是 `AmbientDome` 的颜色；`DeskEast` 整体 +0.84 m 贴东墙（x 1.43–2.99，离墙 1 cm，窗台在桌面上方，不冲突），桌上筐、墙角皮椅、女同事椅跟着平移；删掉粗摆的 `DeskWest2`，留下挨着西侧 a 椅的 `DeskWest`。任务桌、桌面物体、机器人站位都没动。依据写在 `LAYOUT` 的 `src` 和 `PLAN.md` 对照表「布局精简」一行；这两处从此和照片对不上。
- **验证**（只在本机）：`build_scene.py` 重建（`usd/objects` 只有面序变化，已还原）；`check_scene.py` 31/31，任务桌到最近背景碰撞体从 5.5 cm 变成 47.6 cm；`scene_parts.py`（`parts.json` 不变）、`make_manifest.py`；`export_glb.py` 生成 `preview/scene.glb`，用平台同款 three.js 渲染俯视、斜视、头部视角和旧版对比，GLB 里已没有 `Exterior`、`DeskWest2`；`bash scripts/check.sh`（uv 临时环境）87 passed、1 skipped。没跑 Isaac RTX，也没跑任务。
- **Isaac 验证**（`5090-2:/data/robodojo-runs/office-layout-20261029-1415/`，GPU 2；`Assets/` 除 `Room/real_scene1` 外都软链接到共享库）：`render_scenes.py` 出新的 RTX 封面；`g1d` seed 0 拾取、叠块 `success_rate` 1.0、`eval_time` 1，头部相机画面正常（看的是桌面，拍不到窗）。量杯倒豆没跑起来：共享库里本来就没有 `g1d_pour_beans_measuring_cups` 的布局（老缺口，和本次无关），脚本 16 s 退出、不写结果。Open3D 预览（5 个自由视角、15 个照片 / 视频帧对比）在同一目录重渲，服务器的 RoboDojo 环境没有 `pxr`，用的是 `PYTHONPATH=/data/robodojo-runs/usdcore-py310`（pip 装的 usd-core）。
- **部署**（用户同意）：部署机 `d60f1ba` → `f3da0c7`（stash → ff → pop，只有 `HANDOFF.md` 重叠，另外 161 个别人的改动逐字节不变），备份 `.cache/ff-main-20261029-141830/`；`preview/` 覆盖同名文件（`scene.glb`、`render/sim.jpg`、`cmp_/ov_/render_/view_*.jpg`，旧版整个备份在 `.cache/office-layout-preview-before-20261029-142520/`）；没重启平台（部署机 `server.py` 有别的会话未提交的改动），临时会话 POST `/api/scan` 后办公室检查 31/0、`scene.glb` 为新版，未登录 `/api/info` 401。
- **共享库**（用户同意）：`/data/robodojo-assets/Assets/Room/real_scene1` 整个换成验证过的那份（`window_exterior.png` 不再残留，和仓库 `usd/` 逐字节一致，root 644/755）。旧版备份 `/data/robodojo-assets/backups/backup-shared-room1-20261029-142552.tgz`，回滚就在 `Assets/Room` 下删掉 `real_scene1` 再解开它。`g1d`、`g1d_mobile`、`g1d_aurora_lite_ws` 从此用新房间，新采的办公室数据背景和已发布的两份 100 条不同。

### 物体指令名称 + 建模 prompt v3（2026-10-29，`chongzheng/objects-instruction-names`）

- **起因**（用户）：每个物体和变体要有多条从简到详的名称，填进训练指令做泛化、提高指令遵循；应在建模 prompt 里就设计好，并给现有完备物体补上。
- **发现**：指令模板的 `<label>` 原来由 `layout_manager.get_label_descriptions` 从 `description.json` 的 `description`（5 句英文长描述）里随机取一句填入，填进去的是整句而不是名称。现有任务只有 `general_pickup` 用了占位符（单个 `<target>`），G1-D 任务都是固定句子。
- **数据格式**：`description.json` 新增 `names`（10-30 起改为大类 + 3 级，见「最近任务」第一节）。名称必须是名词短语（不带冠词、数量词、位置、比较级、任务角色）；登记开了 `rt_color` 的族（金属杯、陶瓷杯、马克杯整件换色，农夫山泉族只换瓶盖）不写会被换掉的颜色。
- **来源与写入**：名称表是入库的 `scripts/objects/object_names.json`（键是资产 id，Articulation 瓶子写成 Clutter id 的别名），由 `object_names.py apply <物体根目录>` 写进资产，`check` 校验条数、顺序（英文词数和中文字数不减）、措辞，以及最详细的名称全表唯一。没有改生成脚本，因为金属杯、陶瓷杯、垃圾盒、新版塑料杯的脚本还在同事的 `z/objects-*` 分支上没合进 `main`。代价是重新生成后必须再跑一次 `apply`（已写进 SKILL 的第 6 步和「常见坑」）。
- **运行时**（向后兼容）：`load_desc_info` 读 `names`；`get_label_descriptions(..., lang=None)` 有对应语言的名称就返回名称，否则仍返回 `description`；`desc_manager` 按模板里有没有汉字选 `zh`/`en`，同一模板里两个物体共有的名称（如两只量杯共有的 "cup"、"measuring cup"、"plastic measuring cup"）跳过，只剩能区分的几级。官方资产没有 `names`，行为不变。
- **prompt**：`object_registration.py` 升到 `real-object-v3`，新增「指令名称」一节，交付清单加上名称表条目和 `description.json` 的 `names`。旧版确认的记录需要管理员重新点确认才会拿到新 prompt（和 v2 一样）。同步改了 `ASSET_WORKFLOW.md`、`scripts/objects/SKILL.md`、`scripts/datagen/SKILL.md`，平台任务抽屉的实现文本也要求候选物体写成 `<角色标签>`。
- **覆盖范围**：平台 `review_state == done` 的 54 件，即金属杯 7、农夫山泉和东方树叶两族瓶子共 13、陶瓷杯 7、量杯 6、桌面垃圾盒 7、塑料杯 `00001–00007`、马克杯 6、红豆 1，另加 13 个 Articulation 瓶子。名称依据各资产 `description.json` 的 caption 和描述（共享库里有的取共享库，否则取最新的隔离运行目录），并与同事分支生成脚本里的变体参数核对过。
- **验证**：本机 ruff 0.11.7、`git diff --check`，`test_object_names.py` 5 项（名称表合规、校验器能拦住错误、`apply` 只加 `names`、别名、真实 `DescManager` 在中英文模板下两只量杯都只用能区分的名称），`test_server.py` 13 项。`5090-2` 隔离目录 `/data/robodojo-runs/object-names-20261029-010544/`：把 67 件真实的 `description.json` 拷进 `obj/`（原件留在 `obj.before/`），在 `RoboDojo` 环境里跑 `apply` 和 `load_desc_info` 回读，67/67 写入，除 `names` 外字段不变，回读一致。没跑 Isaac 任务（没有任务用到这些物体的占位符）。
- **共享库**（09:10，用户同意）：对 `5090-2:/data/robodojo-assets/Assets/Object/Real2Sim` 跑 `apply`，写了已装的 38 件（瓶子 Clutter、Articulation 各 13 个，量杯 `00002–00005`，塑料杯 `00001–00007`，红豆）。逐个和备份对比：除 `names` 外不变，属主（uid 1008）和权限 644 不变。备份 `/data/robodojo-assets/backups/description-before-names-20261029-091001.tar.gz`，回滚就在 `Object/Real2Sim` 下解开它。
- **剩余**：10-30 已用新格式重写共享库并在平台显示（「最近任务」第一节）。Notion 记录待补录：草稿在 worktree 的 `.cache/notion_draft_object_names.md`（不入库）。

### 数采平台加载提速 + 筛选栏统一（2026-10-29 00:3x，`chongzheng/platform-banzhi-flywheel`）

- **起因**（用户）：平台加载太慢；物体页筛选栏（原生下拉 + 复选框）不协调。
- **测量**：部署机本机每个接口 ≤ 20 ms，慢在公网隧道，实测只有 30–90 KB/s；登录后一次加载 1.85 MB 且都没压缩（回合 634 KB、物体 373 KB、页面 368 KB、材质 270 KB），卡片图是每张约 200 KB 的 PNG 或照片原图。
- **服务端**（`server.py`）：JSON 和 `.html/.json/.md` 文件在客户端支持时 gzip（1.85 MB → 约 230 KB；页面 368 → 114 KB）；GET 的 JSON 带弱 ETag、`Cache-Control: private, no-cache`，数据没变时返回 304；`/file?path=…&w=320|640|1280` 返回 ffmpeg 生成的 WebP 缩略图（缓存在 `.cache/thumbs/`，按路径 + mtime + 大小命名，失败或没有 ffmpeg 时回退原图；场景照片 157 → 25 KB，`image/webp` 类型要手动登记，Python 3.10 的表里没有）。只用标准库加系统 ffmpeg，部署机已有。
- **前端**：卡片、缩略图、抽屉大图改用 `small(p, w)`；灯箱和「原图」链接仍是原文件。下拉组件改成选项按序号回调（`DD`/`ddPick`），物体页负责人、任务页能力维度、评测页状态、质检页 5 个筛选都换成胶囊下拉；「只看有照片参考」改成胶囊开关 `.toggle`，统计文字靠右。
- **验证**：`bash scripts/check.sh` 82 passed、1 skipped（`test_http` 新增 gzip、304、缩略图回退断言）；本机浏览器 10 个页面无报错，场景卡片加载 640 px WebP。
- **下拉修正**（00:5x，用户反馈）：菜单改为和按钮左对齐向右展开，右侧放不下时（`placeMenus()`）才向左，最大宽 420 px、长选项省略号；质检页倍速也换成胶囊下拉并记住倍速（`UI.qaRate`，换回合后沿用）。原先倍速按钮在 `#qa-videos` 里，而这个容器为保住播放进度会在重渲染时整块换回旧节点，导致菜单打不开；现在 `#qa-videos` 只包视频网格。本机用 `make_run` 造的假回合验证：倍速菜单能开、两路视频都是 2×、视频节点和进度保留、任务菜单左缘与按钮对齐。
- **成员管理上移**（10-29 13:1x，用户提出）：账号在仿真平台和数据集通用，所以「成员管理」从仿真平台二级导航移到产品栏用户区（管理员才有的成员图标，`#users`），打开时和数据集页一样隐藏二级导航、两个产品标签都不高亮。
- **事故，已修复**（10-29 12:1x）：`d14a164` 用 `git commit -a` 把工作区里被编辑器旧缓存写回的 `server.py`（停在访客改动做到一半时：有 `guest` 列，没有入口拦截和 `role` 处理）一起提交了，`check.sh` 失败却因 `| tail -1` 没拦住推送；部署机快进到了它，但运行中的进程是 11:42 用完整代码起的，线上访客限制没失效。已从 `6104232` 恢复 `server.py`，部署机文件同步回来。`bcf8cc1` 里 `.ds-side` 的 `thin` 也是同一原因。之后只用显式路径提交，检查用真实退出码判断。
- **数据集页示意说明**（10-29 12:0x，用户要求）：标题旁加琥珀色标签「仅作示意，未支撑实际业务」，页底说明同步。顺带修回 `.ds-side` 的 `scrollbar-width: thin`：`bcf8cc1` 把这一行意外改回了旧版本（同一提交里其余改动都核对过是有意的），筛选栏滚动条又露了出来。
- **访客角色**（10-29 11:3x，用户要求「只能查看，不能进行任何编辑」）：`users` 表加 `guest` 列（旧库启动时自动补，原账号都不是访客；管理员不会同时是访客）。服务端在 `parse_request` 统一拒绝访客的非 GET/HEAD 请求（403，只放行 `/api/logout`、`/api/password`）；`/api/users` 接受 `role`（admin / member / guest），旧的 `admin` 字段仍可用，管理员不能把自己改成别的角色。前端：成员管理表格三种角色、新建账号用分段选择；访客顶栏显示「访客 · 只读」，`guestLock()` 在每次渲染后隐藏新建、同步、审核、上传、删除、批量、质检结论等按钮和勾选框，把 `data-f` 字段设为只读/禁用（只读字段灰底），`api()` 对访客的写请求先拦截提示。`test_server.py` 新增访客断言（读 200，PUT/POST/DELETE 403 且断开连接，可改自己的密码，角色互转）；浏览器里以访客登录核对了物体页、场景抽屉、质检页，并用管理员在成员管理建访客、改角色。
- **访客上线**（11:42，`6104232`）：部署机 stash → ff → pop 无冲突后重启了平台进程（用户确认）。**部署机上另一会话未提交的材质白名单改动（`server.py`、`scripts/scenes/appearance.py`、`index.html`，按场景限定可选材质）随这次重启一起生效**，它让 `test_server.py` 的 `test_randomization_profile`、`test_appearance_settings` 两项失败（测试里的材质被判为不适合该表面），等那位同事提交时一起修。线上核对：临时访客读 200、写 403，已删除；物体 1319（重启前备份里已是 1317，是别人更新了资产镜像，不是这次部署）。
- **批量审核**（10-29 11:1x，用户要求）：物体页批量栏对管理员加「批量通过」「批量退回…」（退回先填一条原因，写进每件的审核记录），只作用于选中件里待审核的本体（`bulkPending()`），变体和其他状态跳过并在确认框里说明；逐件走现有 `PUT review_action`，服务端权限和校验不变。负责人改用胶囊下拉，菜单在屏幕底部时向上展开（`placeMenus` 的 `.up`）。本机用桩掉的 `save` 走过流程：无原因时不发请求，有原因时 3/4 件提交、1 件跳过。
- **滚动顿挫**（同上）：去掉卡片角标 `.pill` 和吸顶二级导航的 `backdrop-filter`（每帧重算模糊，物体页有几百个），抽屉遮罩只在打开时模糊；`.mcard`/`.ds-card` 加 `content-visibility: auto`。页面滚轮改为阻尼滑动（每帧走剩余距离的 14%，至少 1 px，1.5 px 内直接到位）；内层还能滚的面板、横向/缩放手势、打开抽屉或灯箱、`prefers-reduced-motion` 时用原生滚动，键盘/滚动条/`scrollTo` 改动时缓动让位。模拟 3 格滚轮：0 → 300 px 约 32 帧，先快后慢。
- **隐藏内部滚动条**（10-29 11:0x，用户要求）：数据集筛选栏、缩略图条、物体选择列表、杂物类别、抽屉内容、质检列表用 `scrollbar-width: none` + `::-webkit-scrollbar` 隐藏滚动条，仍可滚动；宽表格和代码块保留横向滚动条。
- **分段筛选滑动**（10-29 10:5x，用户要求）：`.segctl` 选中项改成一个滑块 `.seg-thumb`，`render()` 前 `segSnapshot()` 记下每组滑块位置（按 aria-label + 序号），渲染后 `segSlide()` 先放回原位再过渡到新选中项（0.28 s，`prefers-reduced-motion` 下不动画；窗口缩放时重新定位；折叠区里看不到的组让按钮自己上色）。`.slid` 要在第一次测量前加上，否则新选中的按钮会先画黑底再淡出。用 `getAnimations()` 核对过：滑块有 transform/width 过渡，按钮没有背景动画。
- **样式冲突修正**（10-29 10:4x，用户反馈）：新加的胶囊开关原先叫 `.toggle`，和表单里已有的 `label.toggle > input + span` 撞名，评测申请的图像输入 / 泛化等级、登记向导的允许变化属性 / 指令语言 / 杂物类别等 7 处多出一圈外框；改名为 `.pill-toggle`。
- **部署**（00:39，`4f504c2`，00:4x 补 webp 类型）：部署机 stash → ff → pop，别人的改动（`index.html` 评测默认筛选一行、`HANDOFF.md` 追加）保留，只重启平台进程。公网实测：页面 4.4 → 1.1 s，回合 13.3 → 0.3 s，物体 4.2 → 0.6 s，材质 8.8 → 0.5 s，渲染卡片图 136 KB / 1.9 s → 3.6 KB / 0.6 s，未变数据 304；资产数量不变（场景 7、物体 315、任务 65、本体 5、评测 17、研究资产 9、回合 507）。

### BanzhiFlywheel 产品顶栏 + 公开数据集页（2026-10-28 至 10-29，`chongzheng/platform-banzhi-flywheel`，已进 `main` 并部署）

- **起因**（用户）：整个平台叫 BanzhiFlywheel（纯文字 logo），现有平台作为「仿真平台」，并列「数据集」板块；先出设计稿，不替换现在的平台。后续要求：不要大块黑色、顶栏扁平、背景更白、日间 / 夜间 / 跟随系统切换、下拉框学 RoboFlywheel。**数据集板块收录的是外部公开发布的数据集（人工录入），不是我们自产的**；只做商业零售、家居服务两类室内场景。
- **改动**（只动 `src/real2sim_platform/index.html`，服务端和接口不变）：
  - 产品栏 `.gbar`（56 px，白底细线）：字标 `.wordmark`（23 px，粗体 Banzhi + 细体 Flywheel + 蓝点）、「仿真平台 / 数据集」下划线标签、主题切换、一行的用户区。原横向导航降为仿真平台的二级导航 `.side`，数据集页隐藏（`.app.no-sub`）；`--top` = 两栏高度之和。
  - 主题：所有颜色变量改为 `light-dark(日, 夜)`，`<html data-theme>` 取 light / dark / system（`color-scheme` 切换），存 `localStorage['bzf-theme']`，`<head>` 里的一行脚本在首帧前设好。写死的浅色（callout、表头、胶囊、玻璃底、按钮文字等）都换成了变量，新增 `--on-primary`、`--glass`；3D 预览背景读 `.m3d` 的计算颜色。日间整体调白（surface-2 #F8F8F9、边框更浅）。
  - 通用下拉 `dropdown(id, label, opts, cur, pick)`：胶囊按钮 + 浮层菜单，点外面或 Esc 关闭（`UI.dd`）。
  - 数据集页 `#datasets`：页头 4 个统计；左侧分面筛选 `DS_FACETS`（数据类型 真机 / 仿真 / Ego、Episode 对数双滑块、应用领域、室内空间、机器人形态、操作类型、本体、技能、格式、许可、发布平台、本地副本），组内或、组间且，计数动态；右侧顶栏：数量、重置、说明、搜索、排序下拉（推荐 / 规模 / 体量 / 名称）、卡片 / 列表视图切换。卡片仿 RoboFlywheel（图标 + 类型角标、名称、机构、分类行、简介、Episode / 时长、许可和体量）；抽屉有分类、来源链接和本地副本。重新渲染时保留筛选栏滚动位置，选项有固定 id 以保住焦点。
  - **数据**：常量 `DATASETS` 30 条，从用户的 Notion「OSS /mnt/data 数据清单」（公开页面，浏览器读取）挑出与室内服务相关的公开数据集，排除自采 G1-D、转换中间产物和团队上传的 failure 数据；宇树按 G1 WBT 全身遥操作（59 个任务）和 G1 Dex1 桌面（94 个任务）两条汇总。Episode / 时长 / 许可只填了核对过的：AgiBot World Beta 和宇树取自 HF 卡片，RoboMIND / RoboMIND 2.0 / DROID / RoboCOIN / InternData-M1 取自 RoboFlywheel 页面，其余来自 Notion 备注或留空。体量和本地副本来自 Notion。**仓库是公开的，所以没写 Notion 里的本地路径、服务器名和运维备注。** 领域 / 空间 / 技能等分类是初稿。
- **验证**：本机临时库（`/tmp/bzf/`，账号 `preview`）起 `server.py --port 8799`，浏览器 1440 px 下看了数据集页（日间、夜间、下拉展开、筛选后侧栏滚动保持）、仿真平台场景页夜间；早先在 390 px 看过顶栏。`git diff --check` 通过。没跑 `check.sh` 和 `test_server.py`（没动服务端）。Notion 连接器授权后没加载出工具，改用公开页面读取。
- **合并与部署**（10-29 00:0x，用户要求合并到 `5090-2` 的部署并推 `main`，不影响仿真平台现有资产）：五个提交 rebase 到 `origin/main@806f4e6`，冲突只有 `index.html` 的大预览样式（保留 #36 的居中裁剪、用新圆角）和 `HANDOFF.md`（两边的节都留）；main 上的变体跟随本体、场景中文名等函数都在。`bash scripts/check.sh`（uv 临时环境）82 passed、1 skipped；页面脚本 `node --check`；本机浏览器 10 个页面无 JS 报错。部署机 `806f4e6` → `65abd16`（stash → ff → pop，无冲突）：另一个会话 00:01 在部署机改的 `index.html` 一行（评测页默认筛选「全部」）和 `HANDOFF.md` 追加都保留，其余 30 个别人的改动逐字节不变；只重启了平台进程（00:05:13 起），tmux 会话和隧道没动；数据库、资产库镜像、预览图都没碰（数据库在线备份在部署机 `.cache/ff-main-20261029-000442/`，回滚方法见本机 `.agent/ops.local.md`）。部署验证：`test_server.py` 13 passed；本机和公网首页 200、未登录 `/api/info` 401；管理员临时会话：场景 7、物体 315、任务 65、本体 5、评测 17、研究资产 9、回合 507，`assets_ok`。部署机停在 `65abd16`，没为本文件再快进。
- **剩余**：(1) 数据集目录要转正：改成服务端读的数据文件（如 `real2sim/datasets.json`）或接 Notion，并补齐空缺的 Episode / 时长 / 许可、确认分类；(2) 手机宽度下筛选栏堆在列表上方，可改成抽屉；(3) 登录页没有主题切换（跟随上次的选择）。

### 数采平台界面改为 RoboFlywheel 风格（2026-10-28，`chongzheng/platform-ui-refresh`，随上一节一起进 `main` 并部署）

- **起因**（用户）：喜欢 [roboflywheel.com/datasets](https://roboflywheel.com/datasets) 的风格，平台以后也要做类似的数据集页；用 UI UX Pro Max 技能优化现在的数采平台。
- **改动**（只动 `src/real2sim_platform/index.html`，功能和接口不变）：
  - 配色换成黑白极简：主色近黑 `#111113`，中性灰表面，链接和「已登记」这类状态标签用蓝色（`--link`、`.tag.info`）；通过/不通过/待办的语义色不变。圆角 16 px，按钮、搜索框、分段筛选改成胶囊形，分段筛选选中项黑底白字。
  - 左侧边栏改成顶部横向导航（品牌 · 文字导航带计数 · 数据源状态点 · 黑色「同步项目数据」· 用户）。顶栏内边距和 1440 px 内容区对齐；≤ 1240 px 时导航换到第二行横向滚动。数据源信息收进状态点的悬停提示（读屏可读）。QA 面板的 sticky 偏移改为让出顶栏高度 `--top`。
  - 卡片：图片内嵌在卡片里带圆角，角标改成白色半透明胶囊；场景卡片和本体卡片加了「标签在上、数字在下」的灰底统计块（新 helper `stats()`）：场景是照片 / 预览 / env 配置数，本体是站位配置 / env 配置数。KPI 数字改为无衬线粗体。
  - 没有引入外部字体（Google Fonts 在服务器所在网络不稳定），沿用系统字体栈。
- **验证**：本机用临时库起 `server.py`（没有资产库，物体没有渲染图），浏览器在 1440 / 1024 / 390 px 下逐页切换 9 个页面无 JS 报错、无横向溢出，打开过场景详情抽屉；`test_server.py` 13 项通过（本机默认 Python 没有 pytest，用的是另一个 conda 环境）；`git diff --check` 通过。没跑整套 `check.sh`，没在 `5090-2` 上看真实数据。
- **剩余**：要上线需推送、开 PR、合并后按 `.agent/ops.local.md` 重启 `5090-2` 上的平台。手机宽度下同步按钮会换到第二行。下一步可以按参考站做「数据集」页：读 `scripts/datagen/registry.json`，卡片显示回合数、时长、格式、许可证（需要服务端新增接口）。

### 数采平台：变体不审核、跟随本体，物体统计只数本体（2026-10-28 22:xx，`chongzheng/platform-variants-no-review`）

- **用户要求**：变体不需要审核，跟随本体；物体资产的统计只统计本体。取代 #43 的「本体 N + 变体 M」写法。
- **服务端**：`public_object(doc, base)` 的 `review_state` 对变体取本体的（`variant_base()` 按 `auto.variant_of` 找本体；本体不存在时仍按自己算）；列表和保存后的返回都这样。对变体提交 `review_action` 返回 409「变体跟随本体 … 审核」。
- **前端**：`isBase`、`stateOf`（变体取本体的状态，审核完本体后页面上变体立即跟着变）。只数本体：侧栏「物体资产」、总览 KPI 和流程卡、分区标题计数和状态标签、状态分段按钮、工具栏「N 件」及照片/渲染数、待审核角标、资产库抽屉的物体数。按状态筛选只出状态相符的本体卡片。变体详情的审核区只写「泛化变体不单独审核，跟随本体 …」，没有表单。列表视图仍一件一行（变体行显示本体的状态）。
- **实时数据**：侧栏物体 118（记录 315）；Real2Sim 本体 63 = 待重建 6 + 待审核 48 + 完备 9，各筛选下没有状态不符或变体单独出的卡；待审核角标 48；量杯 00000、00002–00005 跟随 00001 显示完备。
- **验证**：`bash scripts/check.sh`（uv 临时环境）82 passed、1 skipped，`test_object_review_and_libraries` 新增变体断言（对变体审核 409、列表里变体取本体状态）；页面脚本 `node --check`。没开浏览器看。

### 量杯变体 00002–00005 装共享库；平台变体始终跟着本体卡片（2026-10-28 21:1x，`chongzheng/platform-variants-follow-base`）

- **装库**（用户要求）：把隔离目录 `measuring-cup-variants-20261028-150013/ovl/Rigid/measuring_cup/0000{2..5}`（生成脚本与 `main` 逐字节一致、`check_object.py` 已通过）原样拷进 `5090-2:/data/robodojo-assets/Assets/Object/Real2Sim/Rigid/measuring_cup/`，`diff -r` 一致，属主 1008。目标目录原本不存在，没有覆盖；装库前清单 `backups/listing-before-measuring-cup-variants-20261028-211322.txt`。按 10-28 搬库之后的做法只放 Real2Sim，不在 RoboDojo 留软链接（`object_dir` 先找 Real2Sim）。本体 00000/00001 仍未装库。装后对共享库副本跑 `check_object.py`（GPU 2）：4 只 OK，倾角 0°，高度等于半高。平台镜像 `/root/RoboDojo_assets` 手动放了这 4 份 `metadata.json`/`description.json`（整体重刷镜像会删掉）。回滚：删掉这 4 个目录。
- **界面**（用户纠正 #43）：#43 让本体不在筛选里的变体单独出卡，用户要变体始终跟着本体。现在 `cardDocs()` 取每件的本体去重：只要本体或任一变体落在当前筛选里就出本体卡，按审核状态筛选时卡片上写「N 个变体待审核」等。实时数据：待审核 57 张卡（48 个待审核本体 + 9 个本身完备/待重建但有变体待审核的本体，如量杯 00001「4 个变体待审核」），没有变体单独出卡，244/244 可见；完备 9 张、待重建 6 张。列表视图不变（变体一行一件）。
- **验证**：`bash scripts/check.sh`（uv 临时环境）82 passed、1 skipped；页面脚本 `node --check`；上面的卡片计数用页面里的函数跑实时数据得到。没开浏览器看。

### 合并开着的 PR（#36、#38–#43）并部署数采平台（2026-10-28 晚，`chongzheng/merge-open-prs-1028b`）

- **用户要求**：合并处理所有 PR，然后部署。
- **合并顺序**（合进 `chongzheng/merge-open-prs-1028b`，再快进推 `main`）：#36 大预览居中裁剪；#38 量杯 00000 作 00001 的变体；#39 三个冷水壶合成变体；#40 场景可编辑中文名（带了一份和 #36 相同的裁剪改动，自动合并后无重复）；#41 建模 prompt v2（照片贴图标签）；#42 量杯变体 00002–00005（包含 #38）；#43 审核计数注明含变体。
- **冲突**：只有 `HANDOFF.md`（开头的会话行和「最近任务」第一节），各 PR 的节都保留，会话行改写成上面这行。
- **验证**：合并结果 `bash scripts/check.sh` 通过（uv 临时环境：ruff 0.11.7，82 passed、1 skipped），页面内联脚本 `node --check` 通过。
- **部署**（21:04）：部署机 `/root/RoboDojo` 从 `65d7d5b` 快进到 `a67584f`（stash → ff → stash pop）。部署前 57 个未提交改动的文件里：21 个和新 `main` 一致（#35/#37/#36/#40 等部署时拷过去的），快进后变干净；`make_pitcher.py`、`make_plastic_cups.py`、`object_registration.py` 正好是上一版 `main`（`224b43f`），取新版本；`index.html`、`test_server.py` 是新 `main` 的子集，也变干净；其余 31 个是别的会话（杨开元等）真正的未提交改动，全部保留。唯一手工处理的是 `real2sim/ASSETS.md`：共享库路径那行取新的 `Object/Real2Sim`，保留部署机追加的 10-23–10-27 各节。119 个未跟踪文件没动。备份（`tracked.patch`、状态、改动文件原样、数据库在线备份）和回滚方法在本机 `.agent/ops.local.md`。
- **部署验证**：RoboDojo 环境 `test_server.py` 13 passed；重启后本机和公网未登录 `/api/info` 401、公网首页 200、页面带新代码；管理员临时会话：物体 315 件（完备 10、待重建 6），场景 7 个，`assets_ok`，冷水壶 00001/00002 挂在 00000 下。没在浏览器里看。
- **没做**：共享资产库没动（量杯变体 00002–00005 仍未装库）；#41 的 prompt v2 会让 v1 确认过的登记显示为「未确认」，要管理员重新确认。

### 量杯 4 个泛化变体 `measuring_cup/00002–00005`（2026-10-28 15:2x，`chongzheng/objects-measuring-cup-variants`）

- 用户要求：量杯在平台上只有一个变体（`00000`），多加几个。
- `make_plastic_cups.py` 新增 `MEASURING_VARIANTS`，`variant_of` 都指向本体 `00001`：透明 170 mm / 500 ml 刻度、烟灰半透明 200 mm / 600 ml、不透明橙色 120 mm / 350 ml、浅蓝半透明 155 mm / 450 ml。截面不变（`measuring_cup_shape.CUP`），只改高度、颜色和透明度，所以 `measuring_cup_shape.in_cavity(p, H)` 对它们同样精确；`shape.MEASURING` 没加项（`collect_office_beans` 按两项解包）。刻度取满口容积约 80%（两只实测量杯都是这个比例），质量按两只实测量杯随高度线性插值（27–80 g），全部是估计值。`clear_pp` 加了 `milky` 参数，`measuring_description` 改为按词表生成；`00000`/`00001` 生成的 `metadata.json`、`description.json` 和上午那版逐字节一致。
- 检查：`5090-2:/data/robodojo-runs/measuring-cup-variants-20261028-150013`（GPU 0），`check_object.py` 6 只量杯全部 OK（倾角 0°，z 等于半高）。渲染看过后调了一次材质（烟灰太不透、橙色偏黄）再重跑。本机 ruff 0.11.7 通过。没跑 `check_cup_beans.py`（截面和杯底与实测量杯相同）。Kit 要设 `OMNI_KIT_ACCEPT_EULA=YES`，否则后台运行卡在 EULA 提示上。
- 平台（部署机，没改平台代码）：只把 `00002–00005` 的 `preview/{sim.png,check.json}` 放进 `real2sim/objects/Rigid/measuring_cup/`，`00000`/`00001` 的预览没动（换 `check.json` 会让它们的审核退回待审核）。数据库在线备份 `.cache/mcup-variants-20261028-151854/`，用种政临时会话扫描。结果：4 件都挂在 `00001` 卡片下，有渲染图，`review_state` 为待审核（要管理员审核）；没填负责人、名称等登记字段。
- 没做：没装共享库，也没进任何任务布局（任务配置写死 `index: [0]`/`[1]`）。

### 量杯合成本体 + 变体并标为完备（2026-10-28 11:3x，`chongzheng/objects-measuring-cup-variant`）

- 用户要求：两只 `measuring_cup` 已按实测尺寸建好，高的作本体、矮的作变体，改成完备，负责人种政。
- 本体 `Rigid/measuring_cup/00001`（500 ml，高 170 mm，60 g），变体 `00000`（400 ml，高 140 mm，40 g）。`make_plastic_cups.py` 给 00000 的 metadata 写 `variant_of: Rigid/measuring_cup/00001`；几何、质量没改，已有模型没有重新生成（共享库仍未装量杯，`ASSETS.md` 不变）。
- 检查：`5090-2:/data/robodojo-runs/measuring-cup-check-20261028`（GPU 4），模型取自 `office-beans-random-20261019` 的 10-19 版本（数据集用的同一份；00000 的副本补了 `variant_of`），`check_object.py` 两只 OK：z=0.070/0.085 m（等于期望）、倾角 0°。在同一目录用新生成器重跑到 `gen/`：00000 带 `variant_of`，质量、尺寸和 10-19 版一致（旧版多一个不生效的 `friction` 键）。本机 `check.sh` 的 ruff 通过；pytest 在隔离目录因没拷 LFS 网格大量失败，与本改动无关，没在完整仓库补跑。
- 平台（部署机，没改平台代码）：`check.json` 和新 `sim.png` 放进 `real2sim/objects/Rigid/measuring_cup/0000{0,1}/preview/`，旧文件和数据库在线备份在 `.cache/mcup-20261028/`。用种政临时会话经 API：扫描；两只都写负责人 `chongzheng`、名称、材质颜色、实测尺寸和质量（尺寸、质量依据都选「实测」）；审核通过。结果两只 `built`、`review_state=done`，00000 的 `variant_of` 指向 00001。没有点「确认建模 prompt」。

### 数采平台：三个 water pitcher 合成一张「冷水壶」卡片（2026-10-28，`chongzheng/platform-pitcher-variants`）

- `Rigid/pitcher/00000–00002` 是 `make_pitcher.py` 同一把壶的烟灰/琥珀/透明三色，之前在物体页是三张都叫 "water pitcher" 的卡片。现在 00001、00002 的 `metadata.json` 写 `"variant_of": "Rigid/pitcher/00000"`，收进 00000 的卡片。
- 改动：`make_pitcher.py` 给非 0 号写 `variant_of`；5090-2 共享库 `/data/robodojo-assets/Assets` 和平台镜像 `/root/RoboDojo_assets/Assets` 里这两份 `metadata.json` 直接补了这个键（仿真运行时不读它）。备份在 `5090-2:/data/robodojo-runs/pitcher-variants-20261028-113722/`（两边原文件 + 平台数据库）。
- 平台录入的中文名（数据库 `name` 字段，记在「种政」名下）：00000「冷水壶」，00001「冷水壶（琥珀色）」，00002「冷水壶（透明）」。另一组 `water_pitcher/00000–00005`（已被驳回、待补实物照片重建）没动。
- 验证：平台重扫后三条的 `auto.variant_of` 符合预期；部署机页面的卡片视图会过滤掉变体。没重启服务，也没在浏览器里看。

### 物体建模 prompt v2：实物标签必须用照片贴图（2026-10-28，`chongzheng/platform-prompt-labels`，未部署）

- **起因**（用户）：平台按 prompt 建的东方树叶、农夫山泉"很假"，而且没有贴纸。原因：`real-object-v1` 的外观只有一句"标签与参考核对"，没说标签怎么做，于是农夫山泉 00000 用了程序画的通用文字和插图，东方树叶第一版标签包满整瓶、瓶型也套了圆瓶模板（`z/objects-plastic-bottle-00006` 下午已改成从照片裁剪，那个分支还没合并）。
- **改动**：`object_registration.py` 模板升到 `real-object-v2`，新增「标签、贴纸与印刷图案」：标签、logo、文字必须从参考照片裁剪并做透视校正或柱面展开、去掉明暗后作纹理，不得省略或用程序绘制的代替；只贴在实物有标签的位置，每块单独网格，≥ 10 px/mm，不透明材质，透明主体透出的背面用纸背色；照片缺的面要求补拍、不编内容；变体可用虚构品牌但位置沿用本体；交付同视角照片对照图，标签不符不算完成。几何一句加了"截面、肩颈比例、盖子逐张对照照片，不套现成模板"。`scripts/objects/SKILL.md` 第 4 步加同样的标签规则（指向 `bottle_label.py` 的 `photo_panel`/`photo_band`/`even_light`），第 8 步改成按每张照片的视角渲染并拼对照图；`ASSET_WORKFLOW.md` 同步版本说明。
- **兼容性**：版本号进了 `revision`，所以 v1 确认过的登记在平台上都会变回"未确认"，管理员重新点确认才会生成新 prompt 和 `modeling_prompt.md`。这是有意的：旧 prompt 正是出问题的那份。
- **验证**：本机 `test_server.py` 13 passed（新增断言：prompt 含标签规则、v1 的确认失效），ruff 0.11.7 check/format、`git diff --check` 通过。本机缺 ruff/pytest 环境，用 `uvx`/`uv run` 临时跑；没跑完整 `scripts/check.sh`（其余单测需要 h5py、opencv 等）。没部署到 `5090-2`。

### 数采平台：Real2Sim 审核计数注明含变体，筛选时变体不再漏显示（2026-10-28，`chongzheng/platform-variant-counts`）

- **用户问题**：Real2Sim 分区显示「全部 260 · 待重建 6 · 待审核 244 · 完备 10」，点开待审核只有 48 张卡、完备 9 张。部署机实时数据核对：计数本身对（6 + 244 + 10 = 260），差额都是泛化变体——计数含变体，卡片视图只给本体出卡、变体挂在本体卡上（待审核 196 个变体、完备 1 个，即 `measuring_cup/00000`，它的 `variant_of` 是 `00001`）。真 bug：按状态筛选时，本体不在筛选结果里的变体完全看不到（待审核里 49 个，本体是完备的 metal_cup、plastic_bottle 00000/00006、ceramic_cup、plastic_box、plastic_cup/00001、plastic_mug、measuring_cup/00001，和待重建的 water_pitcher）。
- **改动**（只有 `index.html`）：分段筛选按钮显示「待审核 244（本体 48 + 变体 196）」（`tally()`）；卡片视图改用 `cardDocs()`：变体只在本体也在同一列表里时才挂到本体卡上，否则单独出卡并标「变体，本体 …」；「全选本组」用同一规则。分区标题上的状态标签仍只显示总数。
- **验证**：`node --check` 页面脚本；用部署机实时物体数据（管理员临时会话拉取，用完 `end_session`）跑页面里的 `libOf`/`cardDocs`/`tally`：待审核 97 张卡（48 本体 + 49 单独的变体），加上本体卡上的变体共 244/244 可见，完备 10/10、待重建 6/6；`test_server.py` 13 passed（uvx pytest），`git diff --check`、任务清单检查通过。本机没 pytest 等依赖，`check.sh` 其余单测没跑（没改 Python）；没开浏览器看。
- **未部署**：部署机 `/root/RoboDojo` 的 `index.html` 有别的会话未提交的改动，没动。

### 自建孪生从 `Object/RoboDojo` 搬到独立的 `Object/Real2Sim` 物体库（2026-10-28，`chongzheng/platform-variant-twins`）

- **起因**（用户）：建模时把 Real2Sim 实物孪生错存进了官方 RoboDojo 物体库，应该单独放 Real2Sim 库。范围（用户选）：全部自建孪生。
- **代码**：
  - `env/global_configs.py` 新增 `OBJECT_LIBRARIES = ("Real2Sim", "RoboDojo")` 和 `object_dir(rel, assets)`：按 `<类型>/<类别>/<编号>` 先在 Real2Sim 库找，再找 RoboDojo。布局和任务配置只写类别和编号，不写库名，所以不用改；编号在两个库之间不重复。
  - `layout_manager.py` 加载物体时用它；`build_asset.py`、`rsi_profile.py`、`rsi_assets.library`（两个库都扫）、`x5_layouts.py`、`run_batch.asset_hashes`、`instance_fit.py`、`prepare_bean_pour_layouts.py`（干扰物从两个库的 Clutter 里选）、`manitwin.py` 的尺寸查重也都改成了两个库。
  - `scripts/objects/make_*.py` 默认写到 `Assets/Object/Real2Sim/...`。不要对 Real2Sim 库跑官方库的 `Rigid/format.py`，它会重排编号。ManiTwin 和 GSO 导入的仍然进 RoboDojo 库（外部数据集，不是孪生）。
  - 平台：扫描时按 `object_dir` 定位，`auto.library` 记录物体在哪个磁盘库（`Real2Sim` / `RoboDojo`）。和 #32 的页面分组（字段 `library`：`real2sim` / `robodojo` / 公开库）合并后，`ownObj` 也认 Real2Sim 磁盘库，所以搬过去的物体默认进「Real2Sim 实物孪生」分区；落地检查命令按物体所在的库生成路径。
- **共享库**（用户同意，11:01）：`5090-2:/data/robodojo-assets/Assets/Object/Real2Sim/` 下共 195 件，126 MB。搬的依据：
  - `metadata.json` 有 `source_asset`（真实场景资产包 scene1/4/5/6/7、real_scene1、pour_scene_v2、scene3_pour_pack），或有 `variant_of`、`measurements_mm`；
  - `ASSETS.md` 里生成脚本的产出（pitcher、water_cup、plastic_cup、red_bean、airpods、plastic_bottle 等）；
  - 平台登记了 `spec.json` 的（cable、microwave、sorting_bin、capybara_plush、soft_block、cloth_patch、long_zip_bag、plastic_mailer、air_freshener、aurora_flange、hammer/00009、mango_prop、wooden_arch_block）。
  - 每件原路径留了相对软链接 `../../../Real2Sim/<id>`，旧代码和老运行目录照常能加载；属主改成和库一致的 1008。搬前目录清单、清单和脚本在 `backups/*-20261028-110056*`，脚本加参数 `undo` 可以原样搬回。平台元数据镜像 `/root/RoboDojo_assets/Assets` 也做了同样的搬迁。
- **验证**：
  - 本机：`check.sh` 里的单测 78 项通过、1 项跳过，包括 `test_server.py` 新增的 Real2Sim 库用例；ruff 0.11.7 通过。
  - `5090-2` 搬前对照：隔离目录 `real2sim-lib-20261028-104917`（本分支，pitcher、water_cup、plastic_cup 只放在 Real2Sim 下）对比 `real2sim-lib-ctrl-…`（`origin/main`），`g1d` seed 0：
    - 倒水两边都是 1.0；
    - 杯对杯两边都是 0.0：初始状态逐毫米相同，失败是这个 seed 本来就不稳（已知）；
    - 拾取 1.0。
  - 搬后：新代码直接用真实共享库跑倒水 1.0、杯对杯 0.0；旧代码经软链接跑倒水 1.0，两边都没有报错。
  - 新平台代码对镜像扫描：195 件归 Real2Sim，官方物体归 RoboDojo。
- **平台修正**：生成脚本按类别名模糊匹配，`bottle/00061`（官方瓶子）因为 `make_plastic_bottle.py` 里有 `"bottle"` 被当成自建、进了 Real2Sim 分区。现在磁盘上在 RoboDojo 库的物体不再匹配生成脚本；`auto.library` 对还没建模型的物体为空。镜像里另把学校纸杯、纸盘（5 件，只在镜像、不在共享库）也搬到了 Real2Sim。
- **部署**（PR #35 合并为 `82bf33c` 后，11:22）：部署机工作区有其他会话的 149 个未提交改动，按上次的做法只替换本 PR 改到的 26 个代码文件，文档不动。其中 `index.html` 部署机上有另一会话 11:12 的照片框 CSS 热修复，用 `git merge-file`（基准 `65d7d5b`）三方合并，无冲突，两边都保留。替换前的文件备份在 `.cache/backup-before-real2sim-lib-20261028-112218.tgz`。部署机上 `test_server.py` 全部通过，按 `.cache/run-platform.sh` 的方式重启，隧道会话没动。
- **跟进**（`chongzheng/platform-variant-section`）：已经建好但还没装库的泛化变体（`metal_cup`、`ceramic_cup`、`iphone_17_pro_max` 的变体，只有 `check.json` 里的 `variant_of`），以及它们的本体，原来落在 RoboDojo 分区，现在也归 Real2Sim。用页面自己的分组代码对线上 279 件跑了一遍：Real2Sim 224 件，RoboDojo 55 件，后者全是磁盘上 RoboDojo 库里的官方物体。
- **遗留**：
  - 软链接是过渡用的：等旧运行目录不再用（它们的 `Assets/Object/RoboDojo/Rigid/pitcher` 等链到共享库），并且主线合并了本分支，再删掉。删之前先确认没有在跑的作业。
  - 平台没部署：`5090-2` 的工作区里有其他会话未提交的改动，等合并后按 `.agent/ops.local.md` 更新。
  - 本机 `Assets/` 是空的，`init_assets.sh` 下载的官方资产没有 Real2Sim 库，自建物体要用生成脚本自己生成。

### 合并全部开着的 PR（#31–#34）并部署数采平台（2026-10-28，`chongzheng/merge-open-prs-1028`）

- **用户要求**：处理当时所有开着的 PR，合并后部署。
- **合并顺序**：按此顺序合进 `chongzheng/merge-open-prs-1028`，再快进推 `main`（GitHub 自动标为已合并）：
  - #31 泛化维度 L1–L3 + 综合等级 G0–G3；
  - #32 物体按资产库分组、Real2Sim 审核、重建负责人、照片排序；
  - #33 `plastic_mug` 实测尺寸 + 5 个变体；
  - #34 吧台岛台（本会话上一节）。
- **冲突**：只有 `HANDOFF.md`。各 PR 的「最近任务」节都保留，「最近历史」两条都留，开头的会话行改写成这一行。#31、#32 都改了 `index.html`、`server.py`、`test_server.py`，自动合并无冲突。
- **验证**：本机合并结果 `bash scripts/check.sh` 通过（82 passed、1 skipped），页面内联脚本 `node --check` 通过。
- **部署**（11:13）：部署机 `/root/RoboDojo` 从 `a21b1ac` 快进到 `65d7d5b`，别的会话的 148 处未提交改动全部保留（前后清单核对过）。平台文件在部署前就已和 `main` 一致（#32 的会话 11:03 部署过）。唯一冲突是 `plastic_mug/00000/spec.json`：平台上的登记字段和 `main` 的 `generalization` 按字段合并。吧台场景的新 LFS 文件、预览（含新 `scene.glb`、RTX 渲染）和马克杯 6 件的预览图从本机同步。重启后 `test_server.py` 13 passed，公网未登录 401、首页 200，平台上吧台场景 11 张照片、马克杯 6 件都有渲染。细节和回滚方法在本机 `.agent/ops.local.md`。
- **没做**：共享资产库没动（吧台岛台版、马克杯变体都没装）；`g1d_counter_mobile` 布局没重新生成。

### 数采平台：物体按资产库分组，Real2Sim 物体管理员审核（2026-10-28，`chongzheng/platform-object-libraries`，已部署）

- **用户要求**：物体资产分类：Real2Sim 单独一组（像场景页的 RoboDojo 基准那样分区，但能收起），RoboDojo 资产库一组，以后的其他公开资产库也能加进来；Real2Sim 物体加管理员审核，按待重建 / 待审核 / 完备查看。按 UI UX Pro Max 做。
- **分组**：物体页每个库是一个可折叠分区（原生 `<details>`，收起状态存浏览器 `localStorage.objLibClosed`）。内置两个库按来源自动归：有生成脚本或实物来源（`ownObj`）→ Real2Sim，其余 → RoboDojo。其他公开库是新的 kind `library`（`id`/`name`/`source`/`description`），只有管理员能在「管理资产库」抽屉里加、删（库里还有物体时不能删）。物体详情「基本信息」里的「资产库」下拉把物体移到某个库（字段 `library`，服务端校验库存在，空 = 按来源自动）。原来的「来源」筛选去掉了（分组已经覆盖）。
- **审核**：状态由服务端 `review_state()` 算，随物体返回：没有建好的模型 → 待重建；建好了、没有对这一版模型的结论 → 待审核；管理员通过 → 完备；退回 → 待重建（必须写原因）。结论记在 `review`（`state/by/at/note/model` + 最近 20 条 `history`），`model` 是 `preview/check.json` 的 `checked_at`（入库无检查记录时为 `library`），模型重建后自动回到待审核。只有管理员能写结论（服务端 403，前端传的 `review` 一律丢弃）。Real2Sim 分区里有按状态的分段筛选，卡片 / 列表带状态标签，管理员侧栏「物体资产」显示待审核角标。
- **重建负责人**（同日追加，用户问每个物体是谁重建的）：物体加 `owner` 字段（平台账号，和任务、本体的负责人同一套），登记向导默认填登记人，抽屉「基本信息」可改；卡片、列表、审核区显示，Real2Sim 物体没填时显示「未指派负责人」；物体页加负责人筛选（我负责的 / 未指派 / 各人）。已有物体都没填，需要补：物体页卡片 / 列表每件左边有勾选框，每组有「全选本组」，勾选后底部浮出批量栏，选人后「批量指派」逐件保存（同一个 PUT，谁都能指派，和单件一致）。批量栏是悬浮的，不占页面流，勾第一件时卡片不会下移。
- **审核区只在待审核时给表单**（同日，用户反馈通过后不该还有意见框）：已通过 / 已退回的物体只显示一个「撤回通过（退回），改回待审核」，服务端动作 `reopen`（管理员、模型已建好、当前不是待审核，记一条 `reopened` 历史）。
- **抽屉里切换变体预览**（同日）：「仿真渲染」下方一排小缩略图（和左侧实拍缩略图同尺寸，角标「本体」或变体编号，悬停看全名），点一下就地换成那件的渲染图，可再点「打开详情」（按钮始终占位，标题高度不变）；原来抽屉底部的「泛化变体」区去掉了。

- **场景中文名可改**（同日，`chongzheng/platform-scene-names`）：每个场景抽屉顶部「名称 → 中文名」，存场景记录的 `name`（只在平台数据库，不改 `scene_spec.json` / `registration.json`），优先于登记名和 `scene_spec.json` 的名字；留空恢复原名。服务端对只改名的保存不重写 `registration.json`（普通保存会重写，未登记场景还会删掉它）。
- **大图改成中心裁剪**（同日，`chongzheng/platform-hero-crop`）：抽屉里实拍 / 渲染大图的竖拍照片原来撑高网格行、底部被裁（看起来是顶部裁剪），现在图片钉在 4:3 框里，`object-fit: cover` 从中心裁，和缩略图一致。
- **实物照片拖动排序**（同日）：抽屉里实拍缩略图可拖动（或聚焦后 Alt + ← / →），第一张是卡片封面。顺序存物体字段 `photo_order`（文件名列表），服务端 `ordered_photos()` 在返回物体时按它排 `auto.photos`，没列进去的新照片排在后面；文件本身不动，`spec.json` 和建模确认不受影响。
- **部署前提**：部署机上有另一会话（10-27 20:48）未提交的平台改动（`catalog_policy.py`、`object_registration.py`、`ASSET_WORKFLOW.md` 和 `server.py`/`index.html`/`test_server.py` 的修改）。本分支以部署机当时的这几个文件为基础改，所以这些改动单独放在分支第一个提交里（原样取自部署机）；部署只替换了 `server.py`、`index.html`、`test_server.py` 三个文件。
- **验证**：本机 `test_server.py` 13 passed（新增 `test_object_review_and_libraries`：没模型不能通过、成员 403、退回必须写原因、重建后回到待审核、库的增删与校验）；`ruff 0.11.7` 检查 `server.py`、`node --check` 页面脚本。浏览器（本机，生产库副本 + 临时管理员）：分区折叠和记忆、加 YCB 库、空原因被拦、退回、通过、移入 YCB、手机宽度无横向滚动。`5090-2` 上同样 13 passed，重启后未登录 401，管理员会话下 Real2Sim 48 件：待审核 41、待重建 7，自定义库 0。
- **剩余**：已有 41 件建好的 Real2Sim 物体全部是待审核，要管理员逐个过。公开库的物体目前只能先登记、再手动移进库；按库目录自动扫描（如 `Assets/Object/<库>/`）没做，等真有第二个库的文件再加。第一个提交顺手按 ruff 格式化了 `test_server.py`（原有一处 E501）。

### 塑料马克杯 `plastic_mug` 完善 + 5 个泛化变体（2026-10-28，`chongzheng/objects-plastic-mug`）

- **用户要求**：完善 `plastic_mug`，增加泛化，然后跑 `check_object`。
- **完善**（`scripts/objects/make_plastic_cups.py`，几何未改）：`metadata.json` 补 `measurements_mm`（键与平台登记一致：总长（含把手）/ 外径 / 高，从网格量，外径只取杯身）= 119.0 / 84.0 / 100.0，与实测误差 0；去掉不生效的 `physics.friction`（量杯同样去掉；运行时本来就用默认 0.6 / 1.5，行为不变）；`metadata.json` 改为 `ensure_ascii=False`。
- **泛化**：登记 `spec.json` 补 `generalization`（count 5，颜色 / 材质 / 尺寸 / 形状可变，`rt_color`、`rt_scale` ±5%），由 agent 代写。`MUG_VARIANTS` 生成 `plastic_mug/00001–00005`（`variant_of` 00000，全部估计）：天蓝儿童杯 80 mm、粉色高身锥形杯 120 mm、藏青陶瓷咖啡杯（壁厚 4 mm、圆环把手、289 g）、烟棕半透明杯（着色 OmniSurface）、薄荷绿圆角方杯（超椭圆截面 SQ=4）。质量 = 网格体积 × 密度（PP 0.9、陶瓷 2.3）。杯身宽 72–84 mm，276–490 ml。`build_mug(g)` 参数化，`plastic_mug_shape.py` 仍只描述 00000（任务杯腔判据不变）。
- **验证**（`5090-2:/data/robodojo-runs/plastic-mug-20261028-102627`，GPU 4）：生成 + 自检（凸包不侵入杯腔）通过；`check_object.py` 6 件马克杯 + 2 件量杯全部 OK（倾角 0°、z 误差 0）；渲染图在本机 `real2sim/objects/Rigid/plastic_mug/0000{0..5}/preview/`。ruff 0.11.7 通过；单测 78 passed，1 failed 是运行目录没同步场景照片（`test_scene_specs_are_complete_and_read_the_model`），与本改动无关。没跑 `check_cup_beans.py`（只覆盖 00000，00000 几何没变）。
- **没做**：预览没同步到部署机（写部署机被权限拦下，等用户确认）；没装共享库（00000 本来也没装）；`RANDOMIZE` 没在任何任务打开；变体没进任何任务布局。

### 吧台场景：过道岛台、天花板、右侧木柜墙、垃圾桶（2026-10-28，`chongzheng/scene-counter-island`）

- **用户要求**：给了 6 张茶水间照片（天花板、垃圾桶细节，以及吧台前多出来的岛台），按照片优化吧台场景 `real_scene2_counter`。照片入库为 `reference/island_{front,right,left,end}.jpg`、`ceiling.jpg`、`bins.jpg`。
- **拟合**：新增 `fit_island.py` → `fit_island.json`。四张岛台照片联合拟合相机、共享焦距和岛台尺寸，相机锚在已拟合的吧台上（海报、架子、台面前沿、凹龛木柱），尺度基准仍是「微波炉宽 0.485 m」。118 个像素约束，中位 3.3 px，最大 25 px。岛台轮廓标注要指定落在跑道形的哪一段，否则会被吸到看不见的一侧（第一次就这样拟歪了）。
- **结果**（细节和置信度表见该目录 `PLAN.md`「岛台」）：
  - 高吧台：顶高 1.091 m，长 4.49 m、宽 0.84 m，左端立在铜色跑道形立柱上，右端由铜鼓座架在绿色岛台上。
  - 绿色岛台：顶高 0.867 m，长 4.83 m、宽 1.15 m，绿色竖向半圆波纹板、铜踢脚。
  - 6 把吧凳：过道侧、靠墙侧各 3 把，座高按 0.75 m 假设。
  - 2 盏线形吊灯：黑杆、3 个铜灯盒，灯盒底面自发光。
  - 吧台靠墙边到吧台台面前沿 1.60 m；靠墙侧吧凳把过道收窄到 1.22 m。
- **顺带改的**：
  - 天花板灯槽原来建成平行于墙，实际是垂直于墙、每 2.6 m 一条（lounge1 反投影 x = −4.97，新照片 0.2 / 2.8），每条配双头筒灯；白色石膏带延伸到整面墙；x > 6.8 改为白色石膏顶。
  - 右侧木柜墙按 island_right 正面照片重排：板缝、消防栓门、饮水机凹槽（原来两槽只隔 5 cm，实际约 17 cm）；木墙在 x = 5.4 结束，之后是刷漆墙。
  - 房间扩到 x = 9.0、y = −7.0（拍照位置在原来的墙外）。
  - 垃圾桶改成圆角不锈钢桶、不锈钢盖、黑底边和脚踏，「可回收物 / 其他垃圾」印刷从照片校正成镂空贴花。
  - `preview.py` 加 `compare_island.jpg`；`plan.jpg` 原来整张都是天花板，现在去掉了 2.5 m 以上的东西。
  - `check_scene.py` 加了岛台碰撞体顶点数、两座台面高度、过道宽 ≥ 1.0 m 三项（25/26，唯一 FAIL 仍是原有的站位提醒）。
- **脚本专家** `scripted_demo.BACK_OFF` 从 0.7 改为 0.5 m。按 `AGV_link` 底盘矩形（0.54 × 0.525 m）扫过 `carry_to_lounge` 的路线，0.7 m 会压到靠墙侧的吧凳，0.6 m 擦边，0.5 m 最小间隙约 9 cm；杯子倒退后仍离台面前沿 0.33 m。
- **用户确认后的两处修改（11:05）**：去掉微波炉（照片里已撤；提示卡改为立在台面上；尺度仍按 `fit_photo.py` 里它的假设尺寸）；客区白色圆桌的扶手椅从 2 把改为 4 把，十字摆放（`CHAIRS`），椅子是布局刚体，所以 `g1d_counter_mobile` 的布局要重新生成才会有 8 把椅子。改后 `check_scene.py` 25/26、RTX 渲染核对过；两个移动任务没重跑（微波炉不在送杯路线上，白桌离蓝桌 2.6 m，送杯只看蓝桌 1.2 m 内的椅子）。
- **验证**：
  - 本机：`fit_island.py`、`build_scene.py`、`check_scene.py`（25/26）、`preview.py`；`scene_parts.py` 重新生成的 `parts.json` 和原来一致；`bash scripts/check.sh` 通过（78 passed、1 skipped）。
  - `5090-2` 隔离目录 `/data/robodojo-runs/counter-island-20261028`（GPU 4/5；资产硬链接自 `pour-deliver-jug-c`，只换 `Room/real_scene2`，共享库没动）：
    - `render_scenes.py` 的 RTX 画面正常，岛台、吧凳、吊灯、灯槽都在，本机 `preview/render/sim.jpg`；
    - `g1d_pour_water_deliver_to_lounge` seed 0 布局 0：success_rate 1.0、eval_time 1；
    - `g1d_deliver_cup_to_lounge` seed 0 前 4 个布局：2/4（eval_time 4）。成功的两个底盘都穿过过道到了圆桌。失败的布局 0、3 都是侧抓时杯子没被抬起（布局 0 被推到 y = −0.16），还没开到岛台。
  - 对照 `/data/robodojo-runs/counter-island-ctrl-20261028`（GPU 6）：同一份代码配旧场景，逐布局结果一样，布局 0 的杯子位置都一样。所以抓杯失败不是岛台造成的，最可能是 10-27 合进 `main` 的夹爪 55 N / 限速 0.064 m/s（这个任务在那之后没人重跑过）。
- **没做**：
  - 抓杯失败没修；
  - 共享库没装：共享库里的 `real_scene2` 还是只有吧台的旧版，客区版也没装；
  - `cam_third`（移动版，房间右前角）现在前景里多了吧台，台面和客区圆桌仍在画面里，没调；
  - 吧凳是静态的（客区扶手椅是可推动的刚体）；
  - 天花板高度 3.20 m 没改：灯槽反投影更像 3.0 m，但木柜墙顶和灯带顶指向 3.0–3.1 m，互相矛盾，留待卷尺。

### 深圳实验室装共享库 + 合并全部开着的 PR（2026-10-27，`chongzheng/merge-open-prs`）

- **用户要求**：深圳实验室装进共享资产库；处理本仓库（`origin` Zheng-Chong/RoboRSR）所有 PR 并合并。`gh` 没设默认仓库时会列出 upstream（RoboDojo 官方）的 10 个外部 PR，那些不是本仓库的，没动。
- **共享库**（经用户同意，15:42）：`5090-2:/data/robodojo-assets/Assets` 新增 `Room/real_scene5`（10-27 整层房间版）和 `Eval_Layout/RoboDojo/g1d_shenzhen_lab`（574 个：拾取 34、杯对杯 55、倒水 48、叠块 55 × seed 0/1/2，和 `g1d_lab` 同一套；量杯任务因共享库没有 `measuring_cup` 不生成，同 10-21）。两者原本都不存在，没有覆盖，装前目录清单在 `backups/listing-before-shenzhen-20261027-154209.txt`。布局在隔离目录 `/data/robodojo-runs/shenzhen-install-20261027`（`Assets/` 除 `Room/real_scene5` 外全部软链接共享库）用当前代码的 `build_asset.build_layouts` 只生成这个配置；同样生成的 `g1d_lab` 和共享库比只差倒豆 / 倒水的豆子粒子参数（共享库仍是旧 4 mm，已知），所以生成输入一致。验证：同目录 `g1d_stack_blocks`、`g1d_general_pickup` seed 0 都是 success_rate 1.0、eval_time 1；拷入后 `diff -r` 一致。平台元数据镜像里本来就有同样的 574 个布局（逐文件一致）。
- **PR**：#30（L2 机器人位姿等级）、#29（RSI v0.6）、#28（倒水 + 送到客区）、#26（夹爪限速 0.064 m/s）、#24（夹爪力传感 + 55 N / 3.6e4）、#25（带盖塑料瓶）按此顺序合进 `chongzheng/merge-open-prs`，再快进推 `main`（GitHub 自动标为已合并）。冲突：
  - `env/robot_manager/robot_config/g1d.py` 夹爪执行器：#24 的 55 N / 3.6e4（10-21 用户拍板的参数）和 #26 的限速都保留（#26 记录里写明两边都留）。**G1-D 夹爪默认物理因此变了**：已有数据都是 20 N / 1e4、不限速时采的（见「剩余事项」）。
  - `HANDOFF.md` 各节都保留（「项目状态」里两条夹爪说明合成一条）；`README.md`、`real2sim/ASSETS.md` 两边新增的行都保留。
  - #29 的 CI 失败是 `rsi_start.py`、`test_rsi_start.py` 两处 import 排序（ruff I001），已修。
- **验证**：本机 `check.sh`（78 passed、1 skipped）。合并后代码在 `5090-2:/data/robodojo-runs/merge-prs-20261027`（GPU 6）跑 `g1d_shenzhen_lab` 量杯 seed 0：success_rate 1.0、eval_time 1（55 N 和限速同时生效的第一次运行）。#28 的移动任务没重跑（要 `g1d_counter_mobile` 布局，隔离目录里没有；作者已验证）。
- **没做**：部署机 `/root/RoboDojo` 没更新到这次的 `main`（上面还有别的会话 150 个未提交文件，要的话照 10-27 15:28 那次做）。
- **平台物体卡片打不开（16:45 修）**：部署机上另一会话 14:03 未提交的 `index.html` 改动（物体抽屉改成「登记确认与统一建模 prompt」）删掉了 `objDeleteBlocker` / `objDeleteButton`，抽屉仍调用后者，点任何物体卡片都报 `ReferenceError`（从 14:04 那次重启起就坏了，和本会话部署无关）。在部署机工作区里把这两个函数按 `HEAD` 原样补回（`modelingBrief` 之后），其余改动不动，仍是未提交状态；改前备份 `.cache/index.html.before-objfix-*`。页面每次加载都重读文件，没重启服务。用临时实例（端口 8799、数据库副本、临时管理员，验证后都删了）在浏览器里复现并确认抽屉能打开、删除按钮在。**那个会话提交时要带上这两个函数。**
- **深圳实验室椅子按照片重建（17:00，用户：椅背实际都是黑的，建模要仔细）**：原来人体工学椅背后贴了一整块浅灰板，看起来像白椅背。现在两种都按 IMG_4948/4949/4950/4954 建：黑色弧形网背（下窄上宽 0.38→0.50 m，半透明网面）加黑色边框和腰托、黑色座框和网面（座面在照片里是实心黑，不透明）、L 形扶手、底盘机构、锥形气杆套、渐细的抛光铝五星脚和双轮脚轮；黑网椅是带立杆的宽头枕，人体工学椅是弯杆上的环形头枕，背后多一块黑色连接壳和一根银灰色 Y 形背撑（只在背面看得到）。椅子离桌面前沿改为 ≥ 0.40 m（脚轮伸得更远）。`check_scene.py` 28/28，三角面 1.4 万；`5090-2` 上 RTX 特写 5 张核对过外观。共享库 `Room/real_scene5` 换成这一版（旧版备份 `backups/backup-shared-room5-20261027-165823.tgz`，`diff -r` 一致；布局不变）；平台的 `scene.glb`、RTX 封面、叠图已换。

### 吧台冷水壶倒水 + 端到客区圆桌：第二个移动操作任务（2026-10-26，`chongzheng/task-pour-deliver-lounge`）

- **用户要求**：吧台场景里"在吧台倒完水，再拿到桌子上"的移动操作，要拼接后的 4 视角视频。用户明确要**用冷水壶倒水**（一开始做成杯对杯倒，被否了）。
- **任务** `g1d_pour_water_deliver_to_lounge`（`g1d_counter_mobile`）：台面上放冷水壶（约 300 ml 水）和水杯。一只手抓壶把往**立在台面上的**杯子里倒水，壶放回原位，另一只手侧抓杯口下方把杯子拿起，底盘开到客区蓝色圆桌放下。判据：`delivered_checks()`（杯 `cup`）加 `is_A_fluid_in_B`（倒出 ≥ 20%，倒出的 ≥ 90% 在杯里；水花碎成 3 mm 小水滴，按洒出算，不像豆子任务那样忽略小团）。2100 步。
- **布局** `build_asset.pour_deliver_layout`（`LOUNGE_TASKS`，seed 0–2 各 10 个）：取 `g1d_pour_water_into_cup` 同一条流水线（`pour_liquid_into_cup` → `swap_bottle_for_pitcher`），再做四件事：随底盘后移 5.3 cm（`MOBILE_BACK`）；去掉台面杂物和 `Geometry`（X5 的相机支架正好立在机器人站的位置，会把移动版底盘推走 8 cm；杂物总让布局稳定性检查不过）；壶限制在 |x| ≤ 0.12、y ≤ -0.44（`JUG_MAX_X/Y`）；豆子换成水。
- **水**：stock 液体（PBD fluid + isosurface，`Linen_Blue.mdl`）改了四处：`particle_mass` 2.7e-5（3 mm 粒子按 1 g/ml，`FluidObject` 默认 0.5 g 重 20 倍，杯子直接从手里滑掉）；`cohesion` 0、去掉 `surface_tension`（真实质量下水抱成一个球整团甩出去）；`damping` 0（0.99 时倾到 75° 还倒不出）；壶里装量 `WATER_FILL`（1.2, 1.2, 1.6），约 300 ml（豆子的 510 ml 换成水对壶把抓握太重）。
- **脚本专家** `scripted_demo.pour_deliver_actions`：`pour_actions` 新增 `fluid_label`、`dry`、`pour_target`、`hold_cup` 参数（默认值不变，壶倒豆行为不变）。水用 `WATER_DRY` 40° 快倾、倒出 `WATER_POUR` 30% 停；`hold_cup=False` 时杯子留在台面、另一只手不动（原来空中托杯那步在这个场景里够不到）。倒完把壶移回原位放下、手沿进来的方向退出回原位；再用 `lift_cup`（从 `deliver_cup_actions` 抽出来，可指定手臂；这里固定用不拿壶的那只手，`arm_for` 按 x 会选到壶那只手，从壶那边伸过去会撞）拿杯，再调 `carry_to_lounge`（同样从 `deliver_cup_actions` 抽出来：后退、绕椅子开到圆桌、降升降柱、放杯、退手）。
- **移动版底盘出生时卡在地柜里**：`g1d_counter_mobile` 原来的根节点 y=-0.80 抄自桌面版；移动版底盘碰撞体和地柜重叠，reset 时被推回 5.3 cm（`base_x_joint` = -0.0527，之后不再变），于是按桌面版调好的物体位置对它都远了 5 cm。`env_cfg/robot/g1d_counter_mobile.yml` 根节点改为 -0.853（就是它实际站的位置，送杯任务行为不变）。`DeliverCupToLoungeG1dCommon` 加了类属性 `CUP`。
- **`cam_third`**：吧台场景原来的第三视角在微波炉后面被挡住。新增 `env_cfg/camera/g1d_counter_mobile_camera.yml`（只给 `g1d_counter_mobile` 用）：相机在房间右前角 (0.7, -3.8, 2.3)，能同时看到吧台和客区圆桌。
- **视频**：`5090-2:/data/robodojo-runs/pour-deliver-20261026/stitch4.sh <回合目录> episode_0000000 <输出>` 把 `cam_head`、`cam_third`、左右腕拼成 2×2（1280×960，带标签）。
- **10-26 下午复查（用户：夹爪和关节没限速、杯子最后没放到桌上）**：两点都属实。① 判据漏洞：握着 72–73 mm 的杯子时夹爪开度约 0.75，旧判据「张开 ≥ 0.6」直接通过，杯子悬在桌面上方时就判了成功、回合结束（送杯任务同样受影响）。`DeliverCupToLoungeG1dCommon` 改成杯子必须落在桌面高度（相对台面初始高度在 `drop ± REST_TOL` 内，`drop` 从 `build_params.json` 算）且夹爪开度 ≥ `OPEN` 0.85。② 限速：仿真里手臂执行器上限 5 rad/s、夹爪没有上限，专家指令也没限幅。新增 `scripted_demo.Limiter`（只对 `LIMITED` 里的本任务生效，其他专家和已有数据不变）：关节离软限位 `REAL_JOINT_MARGIN` 0.05 rad（同真机 `calib_arm_server.py`），每步不超过 `REAL_ARM_VMAX` 0.8 rad/s（标定工具包 docs/05 记录的真机回放最快速度），夹爪指令每步不超过 `REAL_GRIP_RATE`（Dex1-1 的 0.2 m/s 换算，0.15/步，`assemble.json`）。限幅后倒水的快倾（4°/步≈2 rad/s）跟不上、洒了 25%，所以 `pour_actions` 加了 `rate`，本任务用 `WATER_RATE` 0.4。执行器层面（`robot_config/g1d.py` 的 `velocity_limit_sim`）没改，所有 G1-D 任务共用。
- **验证**：本机 `bash scripts/check.sh` 通过（77 个单测）。`5090-2` 隔离目录 `/data/robodojo-runs/pour-deliver-jug-c/`（7 号卡）跑 seed 0 布局 0：`success_rate` 1.0、`eval_time` 1，壶倒出 34%、杯里 33%，底盘全程停在 (0, -0.853)，开到圆桌后放杯、松手才判成功（50 s，1511 帧）；限幅日志：专家原本最大要求单步 0.447 rad（≈13 rad/s）、夹爪单步 0→1，都被截到上限。4 视角视频 `keep/v19_4view.mp4`，本机 `output/pour_deliver/g1d_pour_water_deliver_4view.mp4`（不入库）。对照：同布局不降倾倒速度（v18）倒出 44%、杯里只有 33%。上一版 v17（没限速、旧判据）的成功是假的：杯子还在手里。
- **没做**：回合在松手瞬间结束，视频里看不到手退出；只验证了 seed 0 布局 0（壶 (0.10, -0.45)、杯 (-0.04, -0.43)）。`JUG_MAX_X/Y` 是在相机支架还没去掉时定的（当时底盘被推走，远处的壶够不到），去掉支架后可能可以放宽。`g1d_pour_water_into_cup` 自己的布局（`build_layouts`）没改。没跑完整 `build_asset.py`（服务器缺 `g1d_v4`/`unitree_ros`），布局用 `build_lounge_layouts` 单独生成；共享资产库没动。

### 深圳实验室 `real_scene5_shenzhen_lab` 补成整层房间（2026-10-27，`chongzheng/scene-shenzhen-lab-room`）

- **用户要求**：按 8 张深圳实验室全景照片优化现有场景，包括天花板；物体只要桌子、椅子、架子、隔断，不要细小物品。
- **测量**（`fit_room.py` → `fit_room.json`，照片入库 `reference/IMG_4948–4955.jpg`）：7 张照片是同一站位约 (−1.2, −4.4) 转身拍的，拟合出的机位互相印证。拍照时桌子已被拉离墙、往柜子挪了约 0.3 m，所以尺度取自柜子、墙上三个插座（旧 IMG_4914 相机反投影）和 IMG_4913 的墙角；孪生里桌子仍在登记位置。分 5 步拟合（联合 → 工位腿 → 吊顶设备 → 西墙 → 西墙设备），再把像素反投影到已知平面量家具和灯位。
- **结果**（桌子坐标系，单位 m）：后墙吊顶下沿 2.83、深 0.75（和两根角柱齐平），穿孔铝板天花 2.93；角柱 x ∈ [2.34, 3.28] 和 [−8.19, −7.32]；东墙 x 3.28、西墙 −8.19、电梯墙 y −8.94（西端 x −5.55，往西南凹进到 y −10.60）；3 条灯条 x 0.09 / −3.31 / −5.90，后吊顶筒灯 5 个；两部电梯 KT3 / KT4 关于 x = 0 对称。家具：东墙 5 个工位模块（1.33 m，蓝挡板、活动柜）、西北升降桌、西墙蓝色货架、5 把椅子、电梯厅玻璃栏杆和闸机。数值和依据表在该目录 `PLAN.md`「房间（v2）」。
- **代码**：`build_scene.py` 重写房间部分（10 段墙的轮廓、角柱、两条吊顶、穿孔板贴图、灯条和筒灯、电梯饰面），家具放在 `/Background/Furniture`（同上海实验室，Room 入口和 `scene_parts.py`、`render_scenes.py` 不用改）；灯光改成 3 条灯条 RectLight + 5 个锥形 DiskLight，强度按数值积分让桌面 / 后墙 / 近地面照度和旧标定相当。`check_scene.py` 桌子检查只看 `/World/Table`，新增墙段数、天花封闭、家具落地 / 在轮廓内 / 互不重叠 / 离桌子和站位 ≥ 1 m（28/28）。`preview.py` 加新机位叠图 `compare_room.jpg` 和俯视 `room.jpg`。`parts.json` 重生成（墙面 4 块、桌面、地板不变）。
- **验证**：本机 `check_scene.py` 28/28、`preview.py` 7 个机位叠图（墙角、柱、工位、栏杆、货架都对得上，目测 ≲ 10 px）、ruff、`check.sh`。`5090-2` 隔离目录 `/data/robodojo-runs/shenzhen-room-20261027`（GPU 7；资产硬链接自 `shenzhen-beans-20261021`，只换 `Room/real_scene5`）：`render_scenes.py` 正常；`scripted_demo --env_cfg_type g1d_shenzhen_lab --task_name g1d_pour_beans_measuring_cups --seed 0` success_rate 1.0、eval_time 1，四路相机正常（之后只改了两把远处椅子的朝向，没重跑）。
- **部署**（15:28，用户同意）：部署机 `/root/RoboDojo` 原在 `8838b1c`（另一会话的 `chongzheng/docs-eval-levels-robot-pose`，未进 `main`），在部署机上合并 `2d95c63` 得到 `5b45b39`（只在部署机，没推 GitHub；`HANDOFF.md` 两节都留）后快进。部署机别的会话 150 个未提交文件不动，只把重叠的 `HANDOFF.md`、`real2sim/ASSETS.md` stash 后放回（`ASSETS.md` 学校行取部署机版本、深圳行取新版本），仍是未提交状态；备份 `.cache/ff-deploy-20261027-152647/`。新照片和穿孔板贴图从本机补实体；预览整个换新（`scene.glb` 254 网格、RTX 封面、`compare_room.jpg` 等），旧的在 `.cache/shenzhen-preview-before-room-20261027`。重启后部署机 `test_server.py` 9 项通过，扫描到 14 张照片、新模型和封面，本机和公网首页 200、未登录 `/api/info` 401。
- **没做**：RTX 下按 IMG_4916 重新对色（灯光换了，颜色可能和 10-21 的标定有偏差）；房间尺寸没有卷尺；没装共享库（5090-2 共享库本来就缺 `real_scene5`）。

### G1-D 分级泛化改为「五个维度 × L1–L3 + 综合等级 G0–G3」（2026-10-27，`chongzheng/platform-generalization-axes`）

- **用户要求**：上一版（[PR #30](https://github.com/Zheng-Chong/RoboRSR/pull/30) 的 L0–L5，每级只改一个因素）没有体现「分级」，分级应层层递进、难度递增；按用户给的五个维度重组：空间关系（机器人高度、朝向、离桌距离，桌高，物体位置）、场景视觉（光照、纹理、不同场景）、物体属性（纹理、颜色、同类实例、缩放）、视角成像（相机偏移、图像扰动）、语言对齐（简短 / 详细描述，靠指令区分物体）。
- **方案**（README「三、分级泛化评测集」）：每个维度分 L1 轻度、L2 训练范围全开、L3 分布外（不进训练）；训练布局到 min(最高档, L2)。综合等级 Gk = 所有维度同时取 min(k, 该维度最高档)，G0 孪生 25、G1–G3 各 50；另有单维度诊断（只升一个维度，其余 L0），每维度每档 10，不计分级成绩。每任务约 325 个布局；专家过滤 G0–G2 ≥ 80%。干扰物拆到两处：一般杂物算场景视觉，同类干扰物算语言对齐（不然测不出指令遵循）。各档默认范围见 README 和平台 `AXES`，空间关系的底座范围仍是暂定，要按真机停靠实测定。
- **平台**：`LEVELS` 换成 `AXES`（维度、各档默认范围）和 `GRADES`；登记向导第 4 步每个维度选最高档并改各档范围，下面按选择列出综合等级和诊断的布局数；物体属性 L3 要有角色的保留物体、场景视觉 L3 要有保留场景，没有时默认只开到 L2，手动开 L3 会被拦下；第 3 步去掉「外观随机」，第 4 步去掉「位置随机」「机器人位姿随机」。实现任务文本按维度和综合等级写，并提示三处缺口（见下）。任务抽屉的分级表按综合等级和诊断显示，「已生成」改存 `grades.<G>`（旧的 `levels.<L>` 不再显示）。评测申请的等级改为 G0–G3 和 D（默认 G0–G2），`result.json` 的 `level` 写 "G2" 或 "spatial:L3"。
- **`registration.json`**：去掉 `randomize`、`robot_pose`、`appearance`、`levels`，新增 `generalization`（{维度: {max, ranges}}）、`grades`、`diagnostic`。`g1d_pour_beans_any_cups` 已迁移：原「位置朝向随机 + L0/L1」→ 空间关系最高 L2（L2 保留原登记的范围文字），其余维度 L0。它有 8 个候选杯子，按新方案其实属于物体属性 L2，但原登记没选，没自动加。部署机数据库里这条登记要同样迁移。
- **还没实现**（实现任务文本里都已提示）：底座位姿不能按布局设（`env_cfg/robot/g1d.yml` 的 `default_root_pos` 固定）；评测客户端没有观测图像扰动的接口；`instructions.json` 还没有 `detailed` / `holdout` 的约定和读取。
- **和 RSI 的关系**：`rsi/subjects.yaml` 也是「维度 × L0–L3」，但轴是实例、杂物、表面、灯光、相机；以后可以统一成这五个维度，RSI 补空间关系和语言对齐。
- **验证**：本机 `test_server.py` 9 passed（新字段写入、`max: 0` 保留）、ruff 0.11.7、任务清单检查、`git diff --check`、内联脚本 `node --check`。本机浏览器（临时库）：第 4 步五个维度和默认档位（无保留资产时物体、场景为 L2）、物体开 L3 被拦、降回 L2 通过、语言设 L0 后范围收起；提交测试任务，`registration.json` 和实现任务文本正确（G3 中只开到 L2 的维度停在 L2），已删除；任务抽屉分级表、评测向导等级选项。
- **部署**（[PR #31](https://github.com/Zheng-Chong/RoboRSR/pull/31) 未合并）：数采平台已部署 `a21b1ac`，部署机上另一会话的未提交平台改动三方合并保留（`5090-2` 上 `test_server.py` 12 passed）；数据库里三条任务登记已迁移（保留署名）。中途推送命令出错导致部署机工作区短暂退回旧提交、9 个 LFS 文件变成指针、仓库根目录属主被改，均已恢复并核对。细节和以后的注意事项见本机 `.agent/ops.local.md`。

### RSI 协议 v0.6：基模定为 OpenWAM-α 开源权重，起始评测 = 官方评测集 0 的简化版（2026-10-27，`chongzheng/rsi-openwam-start`）

- **用户要求**：用 OpenWAM 在 RoboDojo 上微调的开源权重作后训练基模，以 RoboDojo 官方评测为起点，但评测要简化。
- **改动**：
  - `rsi/AGENTS.md` v0.6：基模 = HF `OpenWAM/OpenWAM-Alpha-Sim-RoboDojo` `checkpoint_step_60000`（ee；榜单视频里的 ckpt 名是 `New_OpenWAM_RoboDojo_SFT_60k`，就是这份）。R0.5 原来是"5 任务校准 + 24 任务起点"两件事，合成一件：官方评测集 0 上 `rsi/start_eval_tasks.txt` 的 20 个任务各考布局 0–9（`--eval-num 10` 按布局编号取前 10 个，固定），共 200 个回合，同时当起点和校准。去掉的 4 个是能力缺口任务的 `_random`（`push_T`、`sweep_blocks`、`sort_nesting_dolls_by_size`、`arrange_largest_number`，榜单 0–2 分）。封存探针等 R0.4 建好后单独补考。
  - `rsi/rsi.example.yaml`：`models` 只留 OpenWAM（Pi-05 拿掉），`budget.start_eval` 改成任务文件 + 官方 seed 0 + 判定参数，删掉 `calibration`。
  - `rsi/baseline/openwam_alpha_leaderboard.json`：从榜单页面的前端代码（`assets/index-CjJl8yvH.js` 里内嵌的逐任务表）抓出的 OpenWAM-α 54 个任务的 Score 和成功率，加各维度汇总。之前记录"榜单是 JS 渲染、抓不到分数"，其实数据就嵌在 JS 里。
  - `scripts/datagen/rsi_start.py`（+ `test_rsi_start.py`）：读 `<run_id>_<任务>/_result.json` 的逐回合分，和榜单逐任务比较：榜单分落在我们 10 回合均值的 bootstrap 95% 区间 ±5 分内算通过，最多允许 2 个任务不通过；输出 JSON 作 ledger 第 0 行的输入。
- **验证**：本机 `pytest scripts/datagen/test_rsi_start.py` 通过，ruff 0.11.7 检查和格式化通过，YAML 能解析。没跑完整的 `check.sh`（本机 base 环境没有 pytest 和依赖），也没上 GPU 跑起始评测。
- **起始评测 10-27 11:02 已在 `5090-3` 启动**（`5090-2` 当时只有 1 张空卡）：经内网（代理转发 rsync）把 `5090-2:/data/robodojo-runs/leaderboard-baseline-20261022/`（不含 eval_result、logs）和 `/root/miniconda3/envs/openwam-bench` 拷到 `5090-3` 的同一路径，权重 sha256 `78ca4e…0abb`；仿真用 `/data/lfwj/envs/RoboDojo`（另一会话的环境，IsaacLab/cuRobo 在 `/data/lfwj/RoboRSR`）。tmux `rsi-start` 跑运行目录里的 `rsi_start.sh`：三路，策略 GPU 1/2/3、仿真 GPU 5/6/7，run id `rsi_start_openwam_20261027`，跑完自动调用 `rsi_start.py`，结果写 `smoke_results/rsi_start_openwam_20261027.start.json`，日志 `logs/rsi_start_openwam_20261027.log`。预计 2–3 小时。`5090-4` 上也拷了一份权重到同一运行目录，没用上。

### RSI 协议 v0.5：起始评测和每轮考卷压缩（2026-10-26）

- **用户要求**：用 RoboDojo 完整评测作起点太慢，要简化；选了"官方起点用榜单数 + 校准、起始评测 24 任务各 10 回合 + 封存探针、每轮考卷约 400 回合、成绩单按维度汇总"。
- **依据**（10-22 基线，`5090-2:/data/robodojo-runs/leaderboard-baseline-20261022/`）：已经是每卡 10 个并行环境、OpenWAM 批推理，慢在 OpenWAM 推理本身，一路（策略卡 + 仿真卡）每小时约 30 个回合；54 任务原生回合数约 1900 回合，3 路约 21 小时（脚本估每路 15.6 小时）。OpenWAM 25 GB 权重放不下和 Isaac 同卡，`5090-2` 最多 4 路。
- **改动**：`rsi/AGENTS.md` v0.5：R0.5 官方起点不重跑（用榜单逐任务成绩，抽 5 任务 × 10 回合校准），RSI 起点 = 24 任务 × 10 回合（固定布局）+ 封存探针，约 4–5 小时；封存探针改成每任务 10 个布局（L0 2、单维 L2 各 1、全 L2 3），每轮同一组成对比较；成绩单按维度 × 级别汇总（各任务族合并，保留率先在任务内按 L0 归一再合并），考卷要求改成每个维度前沿 ≥ 30 回合且各族大致平均；能力缺口任务每轮 10 个 L0 回合；考试一轮约 430 回合、3.5–4 小时。`rsi.example.yaml` 预算随之改（考卷 250、封存 120、起始评测和校准字段）；`subjects.yaml` 注释改为成绩单合并各族。
- **补充**：第 0 轮加 R0.6，按 R0.5 的作业记录实测每个模型的吞吐 v 和路数 w，考试时长 ≈ 回合数 ÷（v × w），每轮考试控制在 4 小时内（`exam_hours_max`），超出就减考卷，但每个维度前沿不少于 30 回合；两个模型并行时按慢的定节奏。
- **验证**：纯文档，`check.sh`。

### RSI 协议 v0.4：裁判拆成判定层和运维 Agent（2026-10-26）

- **用户要求**：问裁判能不能用 Agent；同意"判定用脚本、运维用 Agent"的方案后要求写进协议。
- **`rsi/AGENTS.md` v0.4**：规则 3 说明裁判分两层和判定不用 agent 的四个原因（看得到一切会漏信息、会被提交里的文字操纵、不可复现、可能和两方同源）；角色表加"裁判运维 Agent"一列（只派发和盯作业、处理故障、两次运行之间维护裁判脚本；不写成绩单、`levels_r`、审计结论、不挑回合、不读两方提交的自由文本、不和两方通信；同一作业最多重跑 3 次；`referee/ops/` 唯一可写，`ops.jsonl` 记每次动作；判定问题交给人）；隔离加第三个 Unix 用户；第五节目录、七步表、G2 门和现状表跟着改；第六节审计加第 7 条（运维日志核对没有挑选回合）；第八节待办加运维 Agent 的作业清单格式、日志格式和运维手册（这几轮手工排查过的故障）。
- **验证**：纯文档改动，`check.sh`。

### RSI 协议 v0.3：标准化的递归迭代流程（2026-10-26）

- **用户要求**：更新 RSI 的 md，定一个标准化的 Recursive 迭代流程。
- **`rsi/AGENTS.md` v0.3**：第五节重写成标准流程：固定的运行目录结构（`rsi-<名>/{config.yaml, referee/, exam/, data/}`）；第 0 轮五步（冻结配置、分池、专家就绪统计（验收率 ≥ 50% 才能给该任务造演示）、封存探针每任务 25 个、基线）；每轮七步（出卷 → 考试 → 发成绩 → 定计划 → 造数据 → 审计 → 训练），每步写明谁做、输入、输出、工具；四道检查门（考卷、考试、数据、退步回退）；停止条件（跑满轮数、连续两轮封存探针没有显著提升、预算用完）；资产、级别、专家的准入只在下一轮开始生效；每轮约 1.5–2 天；每一步现在能不能跑的对照表。第八节待办按现状更新。
- **`rsi/subjects.yaml`**（新）：7 个任务族（12 个 `_random` 基础任务）、5 个维度（实例、干扰物、表面、灯光、相机）各 L0–L3，每一级是一段随机方案；`rsi_profile.py` 加 `compose()` 和命令行（`--pool --levels axis=Lk,... --out`），写作 `pool` 的字段展开成本池全部可用资产。
- **修正**：`x5_layouts.SEED_RANGES` 的考场段原来是 5000–9999，会写进裁判的封存探针号段，改成 5000–8999（协议和 `rsi.example.yaml` 本来就是这样写的）；平台页面同步。`rsi.example.yaml` 加训练起点（`init: previous`）、数据累积、考卷预算 1800（7 族 × 5 维度 × 30 回合是前沿的 60%）、检查门和早停字段。
- **验证**：本机 `check.sh`（`test_subject_levels_compose`：每一级都能合成并通过 `check()`）；`5090-2:/data/robodojo-runs/rsi-gso-20261026/` 上五个维度全 L3 的训练池、考场池方案各生成 3 个 `stack_bowls_random` 布局，`audit` 都通过；考场方案写 seed 9001 被拒。
- **没做**：5.8 表里的裁判脚本（成绩单、批量出卷 / 出数据、ledger、位姿复用审计）、混合训练配方、两方隔离。

### RSI 新实例：GSO 鞋 77 只（装箱），11 个马克杯验证能装液体（倒水）（2026-10-26，`chongzheng/rsi-rooms`）

- **用户要求**：随机化下一步做装箱、倒水的物体实例。
- **约定**：官方 18 只鞋全是鞋跟（高的一端）在 +x，装箱判定要鞋的 +x 朝世界 +x；官方鞋长 0.151–0.189 m。车、牙刷、锤子要逐个定义 `checkpoint`（−x 指车头 / 刷头 / 锤头），白酒瓶的液体初始位置写死在布局里相对瓶子，这两类没做。
- **代码**：`scripts/objects/gso.py`（GSO 模型 zip → RoboDojo 物体：水平主轴转到 x、鞋跟转到 +x、长度缩到 0.15–0.175 m、高度 0.045–0.095 m 之外的不收（拖鞋、靴子），带贴图的 USD + 减面凸分解碰撞体，元数据记 CC-BY 署名和 `source.tasks`）；`test_gso.py`。`instance_fit.py` 加装箱（鞋丢进箱子中间，逐项算任务的 `_shoe_checks`）和倒水（任务那团 0.06 × 0.07 m 的液体直接放在杯底，算任务的 `is_A_fluid_in_B` 97%）。`rsi/assets/imported.json` 加 `gso_shoes`、11 个杯子的任务加 `pour_liquid_into_cup`；`pools.json` 重扫（只多了鞋：训练池 53、考场池 24）。
- **结果**：GSO 1033 个模型里按名字 99 个鞋类，下完 99 个（服务器到 Fuel 约 50 KB/s，8 路并行约 2 小时）→ 转出 77（19 个高度不合格、2 个不是 Shoe 类别、1 个面数碰巧等于一件衣服）。鞋长 0.19 m 时扫描件会卡在箱壁里把箱子弹下桌，改成上限 0.175 m 后 77/77 过装箱检查（官方 3 号鞋作对照）。落定倾角 13 只在 1.8–3.7°（鞋底前翘），放宽到 4°。去重：没有和官方鞋面数相同的；贴图缩略图和 18 只官方鞋的相关最高 0.27（复制件应接近 1）；渲染出来鞋口都朝 +x。杯子：19 个里 11 个装得下（官方 15、16 号作对照都过），细的装不下。
- **验证**（`5090-2:/data/robodojo-runs/rsi-gso-20261026/`，资产 = `rsi-merged-20261025/Assets` + `rsi-assets-20261024/extra_gso`；杯子元数据改在 `extra_inst`）：训练池方案生成 `pack_objects_into_box_random`、`pour_liquid_into_cup_random` 各 12 个布局，新鞋占 10/12、新杯占 7/9 个马克杯，`audit` 通过；保持姿态跑完退出码 0，倒水 `eval_time` 12、无不稳定；装箱 1 个布局判为不稳定，是官方电动牙刷（站着的，被重摆位后倒了），不是新鞋。液体场景并行 21 个环境会 CUDA 非法内存访问，3 个可以。
- **没做**：车、牙刷、锤子、白酒瓶的新实例；新鞋没进共享库；装箱随机布局里站立牙刷不稳的问题。

### RSI 房间变体：换 `Simple_Room` 墙面材质（2026-10-26，短分支 `chongzheng/rsi-rooms`）

- **用户要求**：继续解决随机化（X5 专家暂停，进度在 `chongzheng/x5-experts`）。
- **做法**：不造新房间目录。布局的 `Room` 条目本来就支持 `appearance`（`env/scene_manager/objects/room_overrides.py`，给 Real2Sim 场景换面用的：运行时把指定 mesh 重新绑定到 MDL，世界坐标投影）。`Simple_Room` 的面分组：墙面（`WhitePlastic`：背墙、侧墙、墙角）、木墙板（`WoodWall`）；榜单 12 种彩色房间也只是改了这几种材质的颜色。
- **代码**：随机方案加 `walls`（材质目录列表，只能选本池的，`rsi_profile.check`）；`x5_layouts.py` 对 `Simple_Room*` 每个布局给墙面、木墙板各抽一种写进 `Room.appearance`（`SIMPLE_ROOM_SURFACES`，每米一个贴图重复）；`rsi_assets.layout_assets` 把 `appearance` 里的材质也算进资产，审计覆盖到墙面。平台随机方案抽屉加「墙面材质池」。`real2sim/materials/library.json` 用合并资产重建（`scene_parts.py --library`）：多了 469 种 Poly Haven 材质（原条目一个没变），之前平台上选不到新材质。
- **验证**：本机 `check.sh` 通过（`test_x5_layouts` 加了墙面断言），页面脚本 `node --check`。`5090-2:/data/robodojo-runs/rsi-merged-20261025/`（材质 + 新实例合并的资产）：训练池方案（`walls` = 336 种 Poly Haven 材质）生成 `stack_bowls_random` seed 1201 的 6 个布局，`audit` 通过，保持姿态跑完退出码 0、无不稳定、无 MDL 报错；头部相机最后一帧上角能看到不同的墙面（砖墙等）。
- **没做**：平台没部署、没在浏览器点过；地面踢脚线（`WhitePlastic2`）、窗户、灯没换；新材质的预览缩略图只在服务器的 `real2sim/materials/preview/`（不入库）。

### Aurora 分支本机复测（2026-10-25，尚未提交）

以下为用户提供的 Linux 工作站复测记录，标题及“尚未提交”等措辞保留该次复测结束时的状态；不是本 Windows 会话执行的仿真结果。用户随后已授权本会话将测试修复与记录提交、推送到本分支并提出 PR，提交状态见下方补记。

- 按用户要求检出并更新 `komari/feat-g1d-aurora-tactile@f5a86f7`，独立 worktree 为 `/mnt/data2/Codex-RoboRSR-grippers-20261022/branch_validation_20261025`。原 `integration` 的 `codex/g1d-grippers-local`、未提交文件与本地服务完整保留；等用户提出 PR 请求后再返回原工作区。本次不提交、不推送、不创建 PR。
- 首次 CPU 检查实际为 75 passed / 1 failed：`test_live_bridge_waits_and_rejects_stale` 的模拟生产者直接写最终 NPZ，读线程偶尔读到未写完的文件。正式 `tactile_worker.py` 已原子发布；仅修正测试夹具为临时文件写完再重命名，不放宽消费者完整性检查。修复后 `bash scripts/check.sh 961a9f5`：76 tests / 82 subtests、36 个 Python 文件 lint/format、任务清单、diff 检查通过；该竞态用例另连续 100 次通过。此测试修复与本条记录仍为本地未提交改动，远端原提交不能称为已含修复。
- 冻结模型审计及两套模型三个开度的真实指垫表面对齐通过；47 links、46 joints、75 meshes。远端 LFS 完整 ZIP SHA256 与原交付一致，1,345 个清单成员逐项校验通过。从 ZIP 取出六组原始轨迹，用本分支重新审计，均与记录一致；07/08 仍失败，06 仍不接受为完整触觉任务。
- 复用已有隔离 Isaac Sim 5.1 / IsaacLab 运行环境，在私有 Assets 副本执行本分支默认 30 mm / 20 g 的完整双手任务；154 帧、双侧约 120 mm 实际抬升、搬运、竖直放稳、释放与撤离的严格审计通过。原生轨迹 SHA256 为 `392b653760191e9e20c557bc5cf072030a028510e8e56837671b256968980dc6`。现有厂家 Python 3.10 仿真进程完成四路 Simple/FEM 154 帧，源摘要一致，9,351 个私有运行资源校验通过。没有连接真机、DDS、真实相机，没有修改共享环境或共享资产库。
- 本次重新导出无损 HDF5 与 LeRobot v3，独立读回通过：154 帧、16 维状态/动作、四路视频完整解码，抽取 5 帧的实际 Dataset 输入核对通过。另生成三路原始视角与四触觉同帧合成视频。私有数据库的本体登记/扫描通过，未动旧平台数据库和服务。
- 复测证据、失败原始日志、运行快照、媒体和分支保留凭据位于同级 `validation_20261025/`，不入 Git。当前工作站有非致命文件监听及相机插值告警，原始日志保留；回合完成凭据、严格状态审计和数据/媒体解码均通过。真机安装/TCP、当前硬件标定、双向软体耦合和触觉策略权重仍未验收。本次只新增默认回合，不把它扩大为宽块重跑或 54 项榜单全测。

提交补记（本 Windows 会话，2026-10-25）：按用户后续授权，将上述测试夹具修复与记录提交到 `komari/feat-g1d-aurora-tactile`，随后推送并向 `main` 提出 PR。本会话仅更改此测试的生产者写法，不修改消费者、业务逻辑或断言；Linux 工作站的原工作区、服务与未提交文件不由本会话操作。

本会话实际检查：`bash scripts/check.sh 961a9f5` 通过（76 tests / 82 subtests，36 个 Python 文件 lint/format、任务清单、diff 均通过）。额外在 Windows 系统临时目录连续调用该用例时出现一次读 NPZ 的 `PermissionError`，因此不能称本 Windows 会话的 100 次压力复跑通过；未扩大修改消费者或放宽断言。上文 Linux 100 次通过及仿真/导出结果均来自用户提供的工作站记录。

### Aurora 分支同步主线与完整资料上传（2026-10-25）

- 用户要求先同步远端更新，再上传本分支；明确确认包括完整原始 v3 ZIP（907,275,550 bytes）。已合并 `origin/main@961a9f5` 的 28 个新增提交，三处文本冲突保留双方内容。
- 原 ZIP 当时放在 `real2sim/embodiments/g1d_aurora_lite_ws/delivery/g1d_aurora_fusion_v3_20261024.zip`，通过专用 Git LFS 规则上传（10-31 起移到 GitHub Release `g1d-aurora-fusion-v3-20261024`）；SHA256 `4193982fd25d8ed307213938f6b8b8de09c4bc4b418fb09efc43f3813c1dd339`，含全部原始视频、轨迹、HDF5/LeRobot 样例、预览和原覆盖文件。此为用户明确授权的归档例外，解压输出和私有厂家运行包仍不直接入库。恢复命令见 `scripts/g1d/xense_gripper/INTEGRATION.md`。
- 合并发现主线新增 Dex1 `finger_coupling` 会被 Aurora 继承，但其开闭方向相反；在 Aurora mixin 中显式设为 None，保持交付控制目标。新增回归用例先复现继承 0.002 的失败，再验证修复，Dex1 原逻辑保留。
- 只做 CPU 合并检查，不安装或复测 Isaac/XENSE。`bash scripts/check.sh origin/main` 通过：76 tests / 82 subtests，lint、format、任务清单及 diff 均通过；结果见本体的 `delivery/sync_validation_20261025.json`。下一步沿用该分支，不修改主 worktree 的 `main`。

### G1-D + Aurora Lite / 四路 G1-WS v3 交付接入（2026-10-24）

- 用户确认采用 `g1d_aurora_fusion_v3_20261024.zip`，新增本体 ID 沿用 `g1d_aurora_lite_ws`。模型、CAD/夹爪参考、登记与校准边界、控制适配、完整任务/触觉/数据工具按覆盖包的目录归位。
- 对已有文件只合并 Aurora 增量；保留当前 `build_asset.py` 的场景外观设置，以及 README、数据契约、平台测试与本文件的后续更新。旧 `g1d` / `g1d_mobile` 保留。
- 新增 CPU 接入检查并纳入 `scripts/check.sh`；CI 只拉取新模型所需 LFS。补全 STEP/STP 大小写规则及冻结文件的 LF 规则，避免 Windows 检出改变 SHA。平台相对路径统一 POSIX，修复 Windows 下物体索引与生成器路径序列化失败。
- 来源、文件取舍和交付检查记录见 `scripts/g1d/xense_gripper/INTEGRATION.md` 及 `real2sim/embodiments/g1d_aurora_lite_ws/delivery/`。完整 evidence、HDF5/LeRobot 样例在本 worktree 的 `.cache/aurora-v3-delivery/g1d_aurora_fusion_v3_20261024/`，不入库；预览按项目规则忽略。
- 用户明确要求不再安装/复测 Isaac、XENSE 和整机仿真，按交付方已有证据交付。本机只做代码接入与交付检查；本地隔离 CPU 依赖在收到该指示前已启动准备，未部署共享资产、平台数据库或远程服务。
- 实际检查：`bash scripts/check.sh main` 通过（62 tests / 82 subtests，ruff lint/format、任务清单及 diff 检查通过）；215 文件输入摘要匹配，5 项新增接入检查通过。依赖审计发现隔离 venv 自带 pip 25.0.1 的已知问题，其他扫描包无已知问题；遵用户不再安装要求未升级 pip，原报告保存在 `.cache/aurora-dependency-audit.json`。
- 下一步入口为 `scripts/g1d/xense_gripper/INTEGRATION.md`；本体仍是候选装配，安装/TCP、当前机器零位/相机、材料/动力学和真实 SN 标定保持 pending。厂家专有运行包未包含，未将其加入 Git。

### RSI 任务物体新实例：ManiTwin 碗 7 个、带把马克杯 19 个（2026-10-25，`chongzheng/rsi-instances`，已合并进 `main`）

- **用户要求**：物体实例还没解决，和材质并行做（材质交给另一个会话，分支 `chongzheng/rsi-materials`）。
- **去重改了判据**：10-24 按尺寸去重，把 ManiTwin 的碗、杯几乎全当成"疑似原物"丢了。碗、杯彼此太像，尺寸和形状距离都分不开（同一模型两次采样的倒角距离 0.011–0.019，官方不同碗之间 0.013–0.024），改成按网格面数：和任何 RoboDojo 物体相同就不收。已下载的 938 个 ManiTwin 模型没有一个面数相同，GLB 里的贴图字节也没有相同的；新旧实例并排渲染能区分（红色马克杯放大比过）。
- **代码**：
  - `manitwin.py instances`：碗要求圆、敞口、碗心低，缩放到官方尺寸（直径 0.11–0.18 m、高 ≤ 0.08 m）；马克杯按把手外伸 / 杯口半径 1.4–2.3 认把手，转到把手朝 +x，缩放到高 0.069–0.082 m，在把手外缘往里 3 mm 处写官方同款的两个 `handle` 坐标系；元数据 `source.tasks` 记验证过的任务。`convert` 支持缩放和转向。
  - `x5_layouts.py`：新实例写了 `source.tasks` 的，只换进这些任务（马克杯也用于倒水，没验证装液体）。
  - `scripts/objects/instance_fit.py`：把实例摆成已完成状态（碗叠好、杯挂上），再作为 `--policy_module` 保持 60 步，用任务自己的判定逐项打印 `TASKFIT`。
  - 测试：`test_manitwin.py` 加碗、杯的合成点云；`test_x5_layouts.py` 加 `test_instance_tasks`。
  - `rsi/assets/imported.json` 加 `instances`（来源、缩放、转角、任务、池子、9 个剔除及原因）；`pools.json` 重扫。
- **结果**：碗 15 → 筛出 8 → 7 个（剔除带勺子的）；杯 85 → 筛出 27 → 19 个（剔除落桌倾斜 2.6° 的 1 个、挂不住的 2 个、只在部分挂钩上挂得住的 5 个）。分池：训练池碗 6、杯 15，考场池碗 1、杯 4。
- **验证**（`5090-2:/data/robodojo-runs/rsi-inst-20261025/`，资产 = `rsi-pool-20261024/Assets` 加 `rsi-assets-20261024/extra_inst`，剔除的在 `extra_rejected_inst/`）：落桌检查 35 个（底部原点，34 个 z≈0、倾斜 ≤ 1.5°）；叠碗 `stacked` 和竖直全为 1（含官方对照）；挂杯先用官方杯扫抬高 6–18 mm、6 个挂钩，8 组全 3/3（不抬高时官方杯也只挂住 1/3：挂钩插进了把手），再按 10 mm 让每个杯子轮流上 6 个挂钩，官方杯 0/4/8 都 6/6，新杯 19 个 6/6；用训练池方案生成 `stack_bowls_random`、`hang_mugs_random` 各 12 个布局，新实例占 12/36、23/36，`audit` 通过，保持姿态策略跑完退出码 0、`eval_time` 12、无不稳定。本机 `check.sh` 通过。
- **合并**：和材质分支一起合进 `main`；两边的新资产合在 `5090-2:/data/robodojo-runs/rsi-merged-20261025/Assets`（`rsi-inst-20261025/Assets` 加 `extra_mat`），`pools.json` 在这里重扫，结果正好是材质分支的材质加本分支的实例。之后生成 RSI 数据用这个目录。
- **坑**：评测客户端的回合数取 `EVAL_NUM` 和任务自带数的较小值，一个 seed 文件夹只会用到前 25 个布局，多出的环境重复跑 0 号；同一个 `ROBODOJO_RUN_ID` 会接着旧结果续跑。
- **没做**：装箱的车、牙刷、锤子、鞋（ManiTwin 没有锤子、牙刷，鞋只有 1 只拖鞋，要从 GSO 导；车的 `checkpoint` 要分出车头）；倒水的杯和白酒瓶（要验证装液体）；新实例没进共享库，也没部署平台。

### RSI 新资产：Poly Haven 材质 469 种（2026-10-25，`chongzheng/rsi-materials`，已合并进 `main`）

- **用户要求**：三套评测集用掉官方 504 种材质里的 494 种，训练池只剩 6 种、考场池 2 种；把 Poly Haven 的 CC0 PBR 贴图做成 MDL 材质补上。
- **代码**：`scripts/scenes/polyhaven_materials.py`（标准库，复用 `polyhaven_hdris.get`）：选 `surface_use` 为 floor / wall / object、非航拍、不属于 terrain / road / asphalt / bark / roofing 的贴图，去掉名字（去掉末尾编号后）和官方材质同名的（Stone_Wall、Plywood、Marble、Fabric_Pattern 共 9 个；官方是 NVIDIA vMaterials，145 种没有颜色贴图，没法按图像去重）；下载 1k jpg 的 Diffuse、arm（= ORM 通道顺序）、nor_gl，按官方 `material_0001/Ceiling_Tiles.mdl` 的 OmniPBR 参数写 `material_ph_<id>/ph_<id>.mdl`，写 `polyhaven_materials.json` 记来源；已有的目录跳过，可续跑。单测 `scripts/scenes/test_polyhaven_materials.py`（`check.sh` 跑整个 `scripts/scenes`）。`rsi/assets/imported.json` 加 `materials`，`pools.json` 重新生成。
- **结果**：候选 474 → 下载 469（5 个缺贴图：`book_pattern`、`church_bricks_02`、`leather_red_02`、`leather_red_03` 缺 Diffuse，`gravel_concrete` 缺 arm）→ 渲染检查剔除 0。分池：材质训练池 342 种、考场池 135 种（原来 6 / 2）；T0 仍 937 项，其余池子不变。
- **服务器**：材质在 `5090-2:/data/robodojo-runs/rsi-assets-20261024/extra_mat/Material/`（921 MB），下载缺图的记录在 `extra_rejected_mat/rejected.json`，脚本副本在 `mat_tools/`。共享库没动。
- **验证**：`5090-2` 隔离目录 `rsi-mat-20261025/`（`Assets/` = `rsi-pool-20261024/Assets` 加 `extra_mat` 的软链接合并；GPU 2）：一个 Isaac 进程里依次把每种材质绑到默认桌面和一块 4 m 地板上渲染（`render_materials.py`，只在运行目录），再按 Kit 日志里的 MDL 编译 / 贴图错误和画面亮度筛（`check_renders.py`）。另放两个故意做坏的对照（MDL 语法错、贴图路径错），日志都抓到了（画面分别是红色报错材质和纯白）；469 种都没有报错，联系表 `mat_check/sheet_*.jpg` 看过，纹理正常。偏白的 4 种（`polystyrene`、`white_stucco` 等）原图本来就是浅色。本机 `check.sh` 56 passed 1 skipped。
- **没做**：没用新材质生成 X5 布局、没跑任务；贴图尺度没按 Poly Haven 的实际尺寸（`dimensions_mm`）调 `texture_scale`，和官方材质一样用 1；房间变体（换墙面）。

### RSI 新资产：ManiTwin 干扰物 390 个、Poly Haven HDR 40 张（2026-10-24，直接推 `main`）

- **用户要求**：新的干扰物和实例最重要，去网上找现成的模型库；按"先 ManiTwin 补干扰物、Poly Haven 补 HDR、GSO 第二批"的顺序做。
- **调研**（细节见 `rsi/AGENTS.md` 第八节）：ManiTwin-100K（Apache-2.0，已放出 4259 个、484 类，GLB / USDZ 加抓取、功能点标注）；GSO（CC-BY 4.0，1030 个扫描件，鞋 254 个、玩具 147 个）；Poly Haven（CC0，521 个模型、997 张 HDR）；OmniObject3D、Objaverse-LVIS、Infinigen 可以补充。BEHAVIOR-1K、Lightwheel、ABO 的许可证不能用。**RoboDojo 的杂物库是在 ManiTwin 的工作目录里做的**（`Clutter/clutter.yml` 的 `source_root: /home/pc/ManiTwin/...`），所以导入 ManiTwin 必须去重。
- **代码**：
  - `scripts/objects/manitwin.py`：`select` 按尺寸筛、尺寸去重、规范类别名；`convert` 引用 ManiTwin 模型、关掉它自带的穹顶灯、落到 z = 0、生成减面的凸分解碰撞体、写元数据和描述。
  - `scripts/scenes/polyhaven_hdris.py`：按下载量取室内 HDR。
  - `rsi_assets.py`：`link` 用软链接合并资产目录；`scan` 改为统计**三套**官方评测集（`arx_x5/{0,1,2}`，各 54 个任务、2690 个布局；之前只算了 seed 0）。
  - `layout_manager.py`：不稳定时多打印一行 `Unstable actors`。
  - 测试：`scripts/objects/test_manitwin.py`（已加进 `check.sh`）、`test_link`。
  - `rsi/assets/imported.json`：记录 390 个物体、40 张 HDR 的来源和许可证。
- **结果**：ManiTwin 选出 765 个（尺寸不合适 1032 个、疑似 RoboDojo 原物 647 个，主要是球、瓶、杯、酒瓶、花瓶、眼镜、笔、碗）→ 转换 762 个 → 地面检查通过 450 个（多半失败是生成资产的"朝上"方向不是自然摆放姿态）→ 剔掉倾斜超过 1.5° 的剩 390 个。分池（官方资产加新资产）：T0 937 项；干扰物训练池 280 个、考场池 115 个；HDR 训练池 24 张、考场池 16 张。**材质成了新缺口**：三套评测集用掉了官方 504 种里的 494 种，训练池只剩 6 种。
- **服务器**：资产在 `5090-2:/data/robodojo-runs/rsi-assets-20261024/`（`extra_obj/`、`extra_hdr/`、`extra_rejected/`，ManiTwin 标注的 git 克隆 `mt_git/`）；运行目录 `rsi-pool-20261024/` 的 `Assets/` 是官方资产加这两个目录的软链接合并。共享库没动。
- **验证**：本机 `check.sh` 51 passed 1 skipped。`5090-2`：在桌面上做密集筛查（`stack_bowls_random` 80 个布局，每个 18–22 个干扰物，共 1597 次摆放），不稳定的只有 `correction_tape/00901`（6 次）和 `cutting_board/00900`（2 次），两者地面检查都有 1.7–2° 倾斜，据此加上 1.5° 门槛；剔除后重新做最终验证（25 个布局）：`eval_time` 25，没有不稳定的，没有报错，画面里新物体的贴图正常。
- **没做**：GSO（鞋、玩具）；材质（10-25 已补，见上一节）；房间变体；任务物体的新实例（还要补任务需要的元数据）；生成资产的稳定姿态自动修正（能救回一部分不稳定物体）。

### RSI 资产分池（规则 1 严格口径）+ 干扰物池、新实例、换色缩放接入 X5 布局生成器（2026-10-24，直接推 `main`）

- **用户要求**：先确定干扰物能用多少；房间不单独做，换桌面和墙面；HDR 和物体实例怎么补；然后按计划实现（先做分池和 T0 过滤，再接干扰物池、新实例、换色缩放；房间变体之后再做）。规则 1 的口径由用户选了**严格**：评测布局里用过的，加上没有官方数据的任务（`_random`、开放任务）配置里能抽到的编号，都算榜单保留资产。
- **代码**：
  - 新增 `scripts/datagen/rsi_assets.py`：`scan` 写 `rsi/assets/pools.json`（入库），包含 T0、官方训练见过的、训练池 / 考场池（按资产 id 哈希 7:3 切分，新资产加入不会改变已有资产的归属）；`audit` 检查一个布局目录有没有用到不该用的资产。只有 `scan` 用到 PyYAML，平台只读 json。
  - `rsi_profile.py`：方案加 `pool`（train / exam）、`color`、`scale`；可选项只列出所选池子里的资产和官方训练见过的。
  - `x5_layouts.py`：换实例时把池子里的新实例加进候选，并跳过所有 T0 编号；干扰物来自池子，杂物库的写成 cluttered 条目，其他类别的物体写成不带标签的普通 `Rigid` 条目；`RESTYLE` 白名单按任务、按物体类别打开换色和缩放（缩放后修正落桌高度、质量按 s³ 换算；有东西压在上面的、或压在别的物体上的不缩放）；训练池只能写 seed 1000–4999、考场池只能写 5000–9999；写每个布局前用 `rsi_assets` 检查一遍。
  - 平台：随机方案加池子切换、换色、缩放范围、本池新实例展示；`/api/rsi-options?pool=`。
- **严格口径下现成能用的**（官方资产 `5090-2` 扫描，T0 813 项）：房间只有基础的 2 个；材质两方都能用的 2 种，另有训练池 88 种、考场池 43 种；干扰物训练池 3 个、考场池 2 个（全是字母牌 b / d / j / o / r）；新实例训练池 4 个、考场池 1 个（全是 `Geometry` 的照片、垫块、显示器）；HDR 1 张。宽松口径（只算布局）时原本有 33 个干扰物、16 个新实例，几乎都被 `general_pickup` 配置的 85 个候选（另有 `pack_objects_into_box_random` 的锤子 07、鞋 12）占住。
- **查明的**：14 个房间是同一个 `Simple_Room` 的 12 种纯色加 2 个基础款，所以房间变体可以靠换墙面生成；HDR 在画面里基本看不到，引擎只支持换贴图和调亮度；刚体的 `visual` 只支持纯色（`visual_mdl_path` 只在流体里生效），纯色会盖掉物体原来的贴图；Hunyuan3D 试点（另一个人的运行目录）只做出 3 个没有纹理的形状，10-22 被叫停。
- **验证**：本机 `check.sh` 48 passed 1 skipped（新增 `test_rsi_assets.py`、`test_restyle_scale`，`test_x5_layouts` 和 `test_server` 改成合成分池），页面脚本 `node --check`。`5090-2` 隔离目录 `rsi-layouts-20261023`：严格分池、训练池方案生成 `hang_mugs_random` seed 1001 的 10 个布局（换实例、换色、缩放 0.85–1.15、3 个字母牌干扰物、88 种材质里抽的桌面和地面、灯光、相机角度）→ `rsi_assets.py audit` 通过 → 保持姿态的策略在 Isaac 里跑 10 个布局：退出码 0、`eval_time` 10、没有 PhysX 报错，最后一帧黑色像素占 4–10%（机器人底座）。画面里杯子是纯色、大小不一，字母牌在桌边。
- **没做**：房间变体（换墙面）；新干扰物和新实例；HDR 旋转和颜色；页面没在浏览器里点过；平台没部署。

### 办公室 `real_scene1_office`：墙面、柜子、椅子按照片返工（2026-10-24，`a13ddea` 快进进 `main`，短分支已删除）

- **用户要求**：把墙壁、各种柜子、椅子的建模和材质和真实拍摄对齐。
- **做法**：在 `reference/` 的照片上读像素，用 `cameras_scene.json` 的 SfM 相机反投影到已知平面或多视角三角化；颜色取照片 sRGB 中值当反照率（同实验室 10-23 的墙面做法）。逐项数值和依据在 `build_scene.py` 的 `LAYOUT[...]["src"]`，改前改后对照表在 `PLAN.md`「墙面、柜子、椅子」。
- **改了什么**（只动 `build_scene.py` 的背景部分，桌子、物体、灯光位置不变）：
  - 南墙：墙脚 y=−2.13；电视下深胡桃色腰线 0.83–0.935 m（原 0.95–1.01）、上方玻璃白板、下方带竖缝的墙板和踢脚线，x > −0.12 是通高墙板。
  - 窗台顶 1.09 m、窗槛墙 1.09–1.49 m（原 1.00 / 1.45，投影到 v0260、p4 落在窗台下方），北墙窗下墙板竖缝；东北角包柱改成浅米色。
  - 柜子：门面 y=−1.775（深 0.355，原 0.40）；x 0.30–1.28 玻璃展示柜（白框玻璃门从 0.835 m 起、隔板、下木门），x 1.28–2.00 木门高柜（原整柜止于 1.60），竖条拉手、内缩踢脚、程序生成的木纹贴图 `usd/textures/cabinet_wood.png`。机器人身后矮柜改成敞口木架；新增白色活动柜（x 2.03–2.53，p1、v0340）。
  - 椅子：两种参数化模型，网背办公椅 4 把、墙角的高背皮椅 1 把；墙角椅按三角化的五星脚移到 (1.25, 0.84)（原 (0.90, 0.65)），门边、女同事、西侧 b 三把按脚中心反投影微调。
  - 南墙主墙面厚度 0.12 → 0.10 m，`scene_parts.py` 现在把它识别为墙面（原来因浮点误差被排除）；`parts.json` 墙面 2 块，`library.json` 里办公室 `wall_light` 的颜色和 `tile_m` 跟着更新。
- **验证**：本机 `check_scene.py` 31/31；15 个真实相机用 `render_all.py`（Open3D）重渲染并和照片叠加核对，六个视角的对比图在本机 `real2sim/scenes/real_scene1_office/preview/rework_furniture_sheet.jpg`（不入库）；`scene_parts.py` 重新生成 `parts.json`；`make_manifest.py`；`check.sh`。本机环境：`uv` + Python 3.11，Open3D 需要 arm64 的 libusb（命令见 `REPORT.md`「复现」）。
- **Isaac 验证和部署**（10-24 下午，用户要求"提交更新并部署"）：`5090-2` 隔离目录 `/data/robodojo-runs/office-furniture-20261024-1605/`（GPU 0；`Assets/` 硬链接自 `lab-walls-20261024-1314`，只换 `Room/real_scene1/`）：`render_scenes.py` 正常（RTX 下网背半透明、木纹正常）；`g1d` seed 0 的拾取、叠块、量杯倒豆都是 `success_rate` 1.0、`eval_time` 1，头部相机画面看过。经用户同意装进共享库 `5090-2:/data/robodojo-assets/Assets/Room/real_scene1/`（和隔离目录 `diff -r` 一致；布局没动，`g1d`、`g1d_mobile` 的布局不引用背景路径），旧版备份 `/data/robodojo-assets/backups/backup-shared-room1-20261024-161130.tgz`。平台：部署机检出**没快进**（`server.py`、`index.html`、`HANDOFF.md`、`ASSETS.md` 上有别的会话没提交的改动，和要快进的提交重叠），只把 `main` 版本的 `real2sim/scenes/real_scene1_office/` 改动文件和 `real2sim/materials/library.json` 拷了过去，`preview/` 整个换成新版（15 视角对比图、5 个自由视角、返工对比表、RTX 封面、`scene.glb`）；旧的备份在 `/root/RoboDojo/.cache/office-before-furniture-20261024-161217/`。重启平台后扫描：办公室检查 31/0、51 张预览、封面和 3D 模型都是新的，未登录 `/api/info` 401。
- **部署机更新到 `main`**（16:58，用户同意）：`/root/RoboDojo` 从 `db77167` 快进到 `c1b601c`。别的会话的 28 个未提交文件先 `git stash`（备份 `.cache/ff-main-20261024-165752/local.patch`、`status.txt`），快进后 `stash pop` 无冲突（`server.py`、`index.html` 各一行本地改动保留）；办公室那 12 个文件先还原再快进，木纹 LFS 文件补实际内容。部署机 `test_server.py` 9 项通过，重启后扫描正常。
- **沙发、盆栽返工**（10-24 下午，用户："沙发和盆栽还是有点假"）：沙发外轮廓不变，改成圆角部件、一体靠背垫、带拉扣和滚边的长坐垫、细金属腿、斜靠的圆角抱枕，皮革贴图 `usd/textures/leather.png`；盆栽改成金钱树（34 根直立茎、成对双面小叶）和釉面锥形花盆。依据和数值见 `PLAN.md` 对照表最后两行。验证：`check_scene.py` 31/31；Open3D 叠图（v0160、v0260、p4）轮廓重合；隔离目录里 RTX 封面渲染两轮（第一轮皮革偏红、斑驳，调了色相、斑驳度和粗糙度），`g1d` 拾取 seed 0 `success_rate` 1.0、`eval_time` 1，头部相机画面看过。
- **西墙改磨砂玻璃**（2026-10-25，用户："办公室有门的那个墙面其实是磨砂玻璃"，短分支 `chongzheng/scene-office-furniture`，已快进进 `main`，`a6bb5b5`）：西墙隔断、门上亮窗、门芯原来是几乎全透明的 `glass`，渲染里西墙隐形；改成磨砂膜玻璃（`frosted`，不透明度 0.8）。门改成白框（边梃 5 cm、上下横档）、框内磨砂玻璃、下横档上方 14 cm 透明带、北边梃上不锈钢执手和刷卡器；门北侧的玻璃条改成米色墙板。代码在 `build_scene.py` 的 `add_west_wall`，数值和依据在 `LAYOUT["door"]`、`PLAN.md` 对照表「西墙和门」。验证：`check_scene.py` 31/31；`scene_parts.py` 重新生成 `parts.json`（墙面 2 → 3 块，多了门北侧米色墙板）；`make_manifest.py`；Open3D 重渲染 v0040、v0100、v0160、p0 和照片叠图，v0160 里门框、执手、刷卡器、透明带位置重合。`5090-2` 隔离目录 `/data/robodojo-runs/office-frosted-20261025-1018`（GPU 0）：`render_scenes.py` 封面渲染正常，另用临时改机位的副本（不入库）正对门和隔断拍了两张，RTX 下乳白半透明、白框、执手、刷卡器、透明带都对；没重跑 `g1d` 脚本演示（碰撞体没变，只改了可见网格和材质）。**装库和部署**（10:18，用户同意）：共享库 `Room/real_scene1` 换成这版（含 10-24 的沙发、盆栽，之前库里还是 16:12 的版本），旧版备份 `/data/robodojo-assets/backups/backup-shared-room1-20261025-101800.tgz`，与隔离目录 `diff -rq` 一致；部署机 `/root/RoboDojo` 从 `c3571f3` 快进到 `a6bb5b5`（别的会话 112 个未提交文件先 `git stash`，备份 `.cache/ff-main-20261025-101828/`，`stash pop` 无冲突），平台预览（`scene.glb`、RTX 封面 `render/sim.jpg`、15 张叠图和 5 张自由视角）已换，旧预览备份 `.cache/office-preview-before-frosted-20261025`，平台重启后 `test_server.py` 通过。不确定：p0 里门和隔断之间那一段能看到走廊地面，可能是反光或透明窗，按用户说法整面都做了磨砂；执手、刷卡器、透明带高度和门宽是估计值。`build_scene.py` 在本机重建时 `usd/objects/*.usda` 会因 trimesh 版本不同而面序变化（几何不变），提交前用 `git checkout -- usd/objects` 还原。
- **没做**：柜高 2.05 m、白板顶 2.40 m 在所有照片之外，是估计值；没对机器人头部相机调色。

### 吧台客区 + 第一个移动操作任务（2026-10-23/24，`chongzheng/scene-counter-lounge-mobile`）

- **用户要求**：把吧台旁边的客区（3 张照片：墙纸凹龛、圆桌、蓝色扶手椅）加进吧台场景，做成支持移动操作的场景。用户选定：从移动版分支开（已在 `main` 里）、加一个跨区任务并带脚本专家、椅子做成可推动的刚体、暂时没有卷尺，尺度按先验。
- **场景**（`real2sim/scenes/real_scene2_counter/`，细节见其 `PLAN.md`「左侧客区」）：新增 `fit_lounge.py`，三张照片 `reference/lounge{1,2,3}.jpg` 联合拟合三台相机、凹龛和圆桌（31 个像素约束，最大 12.7 px），尺度只来自「圆桌高 0.75 m」。凹龛宽 5.07 m，在吧台左木柱左侧；吧台左木柱宽从假设的 0.45 m 改为 1.0 m（两组照片的下限）。新增 `usd/lounge.usda`（墙纸和灯带贴图从照片透视校正、两张圆桌、垃圾桶、静态碰撞体），房间扩到 x = −9.84、y = −5.5，客区上方加两块顶灯（未标定）。椅子不在场景 USD 里，摆位写在 `usd/build_params.json` 的 `lounge.chairs`。
- **椅子** `Rigid/lounge_chair/00000`（蓝）、`00001`（白，只换颜色）：`scripts/objects/make_lounge_chair.py`，尺寸按照片估计，7 kg。`RigidObject` 新增布局键 `physics.mass_cap`（默认仍截到 0.5 kg，只有椅子放开），否则椅子 0.5 kg 一碰就飞。
- **env 配置** `g1d_counter_mobile`（`env_cfg/g1d_counter_mobile.yml`、`env_cfg/robot/g1d_counter_mobile.yml`）：移动版 G1-D，起点和升降柱同 `g1d_counter`，`body_states` 打开。`build_asset.py` 的 `SCENES` 加了它，`LOUNGE_TASKS` 给它生成客区任务布局（seed 0–2 各 10 个，按 `任务/seed/序号` 定种子）。
- **任务** `g1d_deliver_cup_to_lounge`：从台面拿塑料杯（`plastic_cup/00000`，\(|x|\) 0.06–0.16 m 随机左右、y −0.46 ~ −0.38），送到客区圆桌放下。判据（`delivered_checks()`）：杯心在桌心半径 −4 cm 内、高度没掉到地上、杯口朝上 15° 内、两个夹爪都张开。1500 步。
- **脚本专家**（`scripted_demo.deliver_cup_actions`）：侧抓（同倒豆的 `cup_grasp`；俯抓会把 30 g 塑料杯夹滑，第一次 GPU 运行就是空手开过去的），抬 8 cm，后退 0.7 m，挑椅子之间最朝向出发点的空档，开过去时把升降柱降到 0.07 m，转向圆桌，按到桌后实测的手–杯偏移放下，张开后沿手指退出再抬手。`Robot.drive` 是 `base_velocity` 的转向 + 直行控制器。
- **框架修复**：`func_parser.is_all_gripper_open` 归一化时没看 `gripper_move.sign`，G1-D 的 Dex1-1（sign −1，正向闭合）全开时算成 0，永远判不过；改成和 `obs_manager._to_gripper_scale` 一致。X5、Franka 的 sign 都是 1，结果不变。之前没有 G1-D 任务用到它。
- **验证**：
  - 本机：`check.sh`（ruff 0.11.7、41 passed 1 skipped、任务清单）；`build_scene.py` + `check_scene.py` 19/20（唯一 FAIL 是吧台站位的固定提醒）；`scene_parts.py` 重新生成 `parts.json`。
  - `5090-2` 隔离目录 `/data/robodojo-runs/counter-lounge-20261023-163001`（1 号卡，和 `owam-server` 共用；其余 7 张卡被另一位同事的 `gpu_hold.py` 占着）：两把椅子 `check_object.py` OK；脚本专家 `--env_cfg_type g1d_counter_mobile --seed 0` 前 4 个布局 4/4 成功（左手 1 个、右手 3 个），`_result.json` `success_rate` 1.0、`eval_time` 4。头部相机截图在本机 `output/deliver_head.jpg`（不入库）。
  - 没跑：完整 `build_asset.py`（服务器缺 `g1d_v4`/`unitree_ros`，布局用 `build_lounge_layouts` 单独生成），seed 1、2，`body_probe.py`，椅子被推开的专门测试。
- **10-24 下午补**（用户：顶部太假、3D 预览没更新）：房间加 3.20 m 穿孔木天花板、客区木吊顶做实并用自发光底面、白色石膏带和筒灯灯槽，木柱和木柜墙顶到天花板，顶灯挪到天花板（吧台画面会略暗一点）；改完隔离目录里送杯 seed 0 布局 0 仍然成功。平台 `/file` 对 `.glb` 和 `preview/` 下的渲染图改为 `no-cache`（原来的 `stale-while-revalidate` 让重建后的第一次打开总是旧模型），实拍照片和视频不变。
- **椅子进预览**：椅子在仿真里是布局刚体，不在 Room 里，所以场景渲染和平台 3D 预览原来没有椅子。`build_scene.py` 另写 `usd/chairs.usda`（和资产同一份几何，`make_lounge_chair.build()`，按 `build_params.json` 的标称摆位）和 `usd/preview.usda`（= `scene.usda` + 椅子）；`export_glb.py`、`render_scenes.py` 有 `preview.usda` 时用它。仿真用的 `real_scene2.usd`、`scene.usda` 不变。
- **椅子按照片重建结构**（10-24 傍晚，用户：结构和照片不一样）：原来是一条后背带加两段分开的矮扶手、下面一块平座板；改成平面 U 形、一圈软包底座托内嵌坐垫、一片连续弧形壳（顶边后高前低，两侧前段落到底座，后面一道圆角镂空）。各面组顶点分开，硬边不再被平滑法线抹掉；`build_scene.py` 的 `mesh()` 加 `normals=` 让预览椅子用资产的法线。隔离目录里重新生成资产，`check_object.py` 两把 OK。
- **共享资产库没动**：`lounge_chair`、新的 `Room/real_scene2`（带客区）、`Eval_Layout/RoboDojo/g1d_counter_mobile/` 都只在隔离目录里。装库要先征得用户同意；新 `real_scene2` 也会改变 `g1d_counter` 的画面左侧（原来是一面刷漆墙加挂画），吧台本身几何不变。
### RSI 协议初版 `rsi/AGENTS.md`（2026-10-24，直接推 `main`，只有文档）

- **用户要求**：① RoboDojo 评测用到的随机资产，生产数据时必须保留（第一规则；用户原话里的"拼车"按语音误识别理解为"评测"）；② 给 coding agent 能做泛化的操作（探索边际），避免押题、抄答案；③ 多 agent：一个改进数据、一个改进评测，二者对抗、不能互相通信；④ 写成类似 AGENT.md 的东西，给定模型、训练资源、评测平台就能跑 RSI。
- **内容**：三条硬规则；资产分三层（T0 官方保留、T1 考场池、T2 训练池，剩余资产 7:3 分 T2 / T1）；数据方、评测方、裁判（确定性脚本 + 人工）的权限和 seed 段；泛化算子表；成绩单只给分档的科目成绩（信息流唯一通道）；每轮流程、封存探针（画"轮数 → 泛化"曲线）、固定训练配方；裁判审计清单；`rsi/rsi.example.yaml` 输入配置；v0.1 缺口清单。
- **规则 1 的实测依据**（`5090-2` 上统计官方 `arx_x5/0` 全部 54 个任务）：房间 14 个全被评测用掉（基础任务 2 个，`_random` 12 个）；材质 504 种里评测用了 374 种，没用过的 130 种；杂物 193 个实例里评测用了 192 个（`_random` 191，`general_pickup` 145），官方训练数据里没有杂物；`_random` 独有物体实例 95 个；HDR 只有 1 张（基础任务也用）。所以房间和干扰物只能靠新资产做随机。
- **和现有代码的冲突**：10-23 提交的 `x5_layouts.py` 和平台随机方案能选到 T0 资产，违反规则 1，要先做裁判的 T0 统计和池子过滤（协议第八节 P0）。
- **验证**：只有文档；`check.sh`。
- **v0.2（同日，用户觉得 80% / 20% 不合适）**：看了官方仿真榜单（2026-10-24 版，61 个模型）后，难度调整改为用 Score（0–100 部分完成分）和相对本任务 L0 的保留率 ρ：ρ 的置信下界 ≥ 0.7 升级、上界 < 0.3 降级，每个科目、每个级别至少 30 回合，15% 回合留作 L0 锚点；L0 Score < 10 的任务算能力缺口，不调难度。依据（Gen-Std → Gen-Rand，按 Score）：OpenWAM-α 33.16 → 8.26（ρ 0.25，成功率 25.56% → 4.11%），Pi-05 20.93 → 5.82（0.28，14.89% → 1.44%），VPP2 0.40，Simate-beta 0.73，WorldScape-R²SI 0.84，HexaShell-Preview 0.81。总分：OpenWAM-α 17.18 / 11.92%（第 14），Pi-05 11.44 / 6.93%（第 22）。

### 上海实验室 `real_scene3_lab`：墙面去掉照片贴图，角落放一台 G1-D（2026-10-23，`chongzheng/scene-lab-walls`）

- **用户要求**：墙面不要用贴图；角落里那台 G1-D 直接放一个 G1-D 模型过去。
- **墙面**（`build_scene.py` 的 `WALL_SPANS`、`MULLIONS`、`DOOR`、`BOARDS`、`TV`）：四张墙面照片贴图和抠图补色的代码都删了。墙改成纯色饰面，颜色取照片中值：南墙是玻璃隔断（不透明绿灰色，带竖框）、白墙和一扇白门；北墙是白墙，挂一块黑边白板和一块黑屏；东西两面是深灰吸音板加踢脚线，挂黑边白板；西墙 y > 2.5 是白墙。位置由照片像素反投影得到，表格见 `PLAN.md`「墙面（v3）」。墙面网格带米制 UV，平台换材质可以用；材质库里实验室的 4 个照片墙条目换成 `paint`、`acoustic` 两个（`library.json` 只动了这几条，`test_server.py` 跟着改）。
- **G1-D**：用 `real2sim/robot/g1d_v4/g1_d_full_dex1_v4.urdf` 做正运动学（两肘 1.2 rad，手臂下垂和 p3 一致；其余关节为 0），材质和仿真里的 G1-D 一致（机身、手臂、底盘、升降柱哑光金属，夹爪、头、腰、轮子和前臂一圈黑色，规则抄自 `env/robot_manager/robot_config/g1d.py`；URDF 里的蓝白色是 CAD 默认色，仿真不用），每个网格单独抽稀，共约 5.5 万面，写成二进制层 `usd/g1d.usdc`（1.2 MB，走 LFS），由 `/Background/Furniture/g1d_0` 引用，位置 (−2.22, 2.92)、面朝 −Y。碰撞体是底盘、上身两个盒子；它不是 articulation，不会动。位置取 p3（p2 偏 0.4–0.7 m）。构建要多装 `fast-simplification`（`PLAN.md` 里的命令已更新）。
- **验证**：`check_scene.py` 24/24；`preview.py` 的四张照片对比里墙面分段和照片对得上，p3 视角下 G1-D 和照片里的机器人重合；`parts.json` 的墙面识别为 6 块（玻璃、门、竖框按名字排除）；本机 `check.sh` 46 passed、1 skipped。10-24 在 `5090-2` 隔离目录 `/data/robodojo-runs/lab-walls-20261024-1314/`（GPU 0；`Assets/` 拷自 `lab-furniture-install-20261022-085858`，只换了 `Room/real_scene3/`）验证：`render_scenes.py` 正常；`g1d_lab` seed 0 的拾取、叠块、量杯倒豆都是 1.0、`eval_time` 1。之后（用户指出夹爪不是黑的）改了 G1-D 的材质，重跑 `render_scenes.py` 和拾取 seed 0（1.0），头部相机里角落那台和工作的那台外观一致。10-24 经用户同意装进共享库 `5090-2:/data/robodojo-assets/Assets/Room/real_scene3/`（和隔离目录 `diff -r` 一致，布局没动、也没有布局引用旧墙面路径），旧版备份 `/data/robodojo-assets/backups/backup-shared-20261024-135419.tgz`；平台部署机只替换了这个场景 `preview/` 下的五个展示文件（旧的在 `/root/RoboDojo/.cache/lab-preview-before-walls-20261024-135438/`），部署机检出没快进（上面有别的会话没提交的改动），所以平台抽屉里的检查数和材质库条目还是旧的。
- **坑**：其他卡满载时，只给 `--device cuda:N` 不够，RTX 会用所有卡渲染，Vulkan 报显存不足后进程卡死（要 `kill -9`）。要加 Kit 参数 `--/renderer/multiGpu/enabled=false --/renderer/multiGpu/maxGpuCount=1 --/renderer/activeGpu=N`；`scripted_demo` 通过 `main(extra_kit_args=...)` 传。

### 数采平台：上游榜单任务的泛化随机方案 + X5 布局生成器（2026-10-23，直接推 `main`）

- **用户要求**：把上游引擎已经支持的随机项都在数采平台上实现（RSI 的"课程"要覆盖 RoboDojo `_random` 测的泛化）。实现是另一个会话（不在 Cursor 里，可能是 Codex / Claude 桌面端）在 `../RoboDojo-wt-leaderboard` 里写好、没提交的；用户让本会话接手，本会话审查、修了相机扰动、补测试和 GPU 验证后提交。
- **RoboDojo `_random` 测的**（统计官方 `arx_x5/0` 全部 12 对布局）：没见过的实例（编号和训练分开）、7–20 个干扰物、11–12 种房间、每 30 个布局 22–30 种桌面 / 地面材质；所有任务都随机位置，部分随机朝向。官方训练数据（34 个基础任务）全是同一房间、同一桌面、无干扰物，所以只用官方数据就是 clean-to-random。榜单不测的：灯光、HDR、相机扰动、指令改写、尺寸、颜色。
- **代码**：
  - `scripts/datagen/rsi_profile.py`：方案格式和校验（只用标准库，平台服务端直接导入）。方案写 `real2sim/benchmark_tasks/<任务>/randomization.json`，入库。
  - `scripts/datagen/x5_layouts.py`：上游引擎只回放布局、没有生成器，这个脚本以官方评测布局为结构模板重抽：位置 / 朝向只在任务配置自己的范围里（配置写死位置的物体不动，从不照抄评测布局）、实例只抽基础任务的训练侧编号（`_random` 独有编号不抽）、干扰物（杂物库、稳定面、±30°）、房间、桌面 / 地面 MDL 材质、HDR 和亮度、额外灯光（类型、数量、亮度、色温）、头部相机角度扰动（生成 git 忽略的 `env_cfg/arx_x5_rsi_<任务>.yml`、`env_cfg/camera/rsi_<任务>.yml`）。写 `split.json`（默认 train）和 `report_<任务>.json`；seed 0 拒绝。
  - 平台：任务抽屉新增「泛化随机方案」（只对上游任务显示）：物体（位置、朝向、实例，列出训练侧和留出编号）、干扰物、房间与表面（房间、MDL 材质搜索选择）、背景 HDR、灯光、相机扰动；`PUT /api/items?kind=task` 的 `randomization` 字段经校验后写文件；`GET /api/rsi-options` 给选项。`datagen/SKILL.md` 新增「上游榜单任务（dual X5）的随机布局」。CI / `check.sh` 加 `shapely rtree transforms3d`。
- **本会话改的**：相机扰动去掉平移，只留角度；方案里写 `pos_m` 会被校验拒绝。原因：`stack_bowls_random` 10 个布局开 ±2 cm / ±2° 时第 2、4、6 号并行环境头部相机最后一帧 45–98% 全黑（两次都是这三个）；同样布局不开相机扰动、或只开角度，10/10 正常。没查清平移撞到了什么（相机在 z = 1.308，`camera_stand` 顶部约同高，"只往上抬"也照样黑）。另外：ruff 格式、`.gitignore` 两条、`test_camera_configs`、页面文案。
- **验证**：本机 `check.sh` 46 passed 1 skipped（含 `test_x5_layouts.py` 4 项、`test_randomization_profile`），页面脚本 `node --check`。`5090-2` 隔离目录 `/data/robodojo-runs/rsi-layouts-20261023/`（另一会话 13:55 建的，本会话沿用；`Assets` 软链接到 `leaderboard-baseline-20261022` 的官方资产，`Eval_Layout` 单独）：
  - 另一会话已在 seed 901 给 54 个任务各生成 5 个布局；本会话用它的 `rsi_check.py` 复查：留出实例 0 次，干扰物 8–15 个；"和评测布局同位置"的都是配置里写死位置的物体（相机支架、棋盘棋子、麻将槽位等），"超出范围"都是锚点不在原点的槽位物体（检查脚本判得粗，官方布局本身也报）。`play_stacking_toy` 有 2 处足迹重叠没细查。
  - 端到端：全部随机项（14 个房间中的 Simple_Room、20 种桌面 + 20 种地面材质、HDR 亮度 600–1400、1–3 盏灯含平行光、8–15 个干扰物、相机 ±2°）→ `x5_layouts.py --seed 905 --count 10 --split val` → 保持姿态的策略（`rsi_hold.py`，不带 `--allow_train_layouts`）跑 10 个布局：退出码 0、`eval_time` 10、10/10 无黑块，画面各不相同。
- **没做**：页面没在浏览器里点过（只有服务端单测和语法检查）；没部署到 `5090-2:/root/RoboDojo`。
### 真机 Motus eps380 倒豆模型：按真机数采对齐后的仿真评测，夹爪两指联动（2026-10-23/24）

- **用户要求**：只测 ModelScope `Vincia/WanVlmMask-G1DPourBeansAbsQpos64Eps380-38500`（64 步动作块），并把仿真对齐到真机数采：杯子放正、按真机摆放、高度 / 站位 / 手臂起始对齐、左杯换成真机的杯子、豆子数和指令都和真机一致；夹爪闭合要和真机一样居中。
- **模型和数据**：权重在 `rtx5090-180:/home/work/wenjj/ckpt/`（sha256 与 ModelScope 一致 `6570e7f0…`），训练配置 `/home/work/wenjj/MotusV2/configs/g1d_pour_beans_wan_vlm_mask.yaml`（stitch aspect、qpos、gdr 1、ratio 8）。训练数据 `dsw-4:/mnt/data/datasets/G1D-自采数据/G1D-PourBeansEps380`（OSS 挂载，380 条，5 种中文指令，原文在 `meta/tasks_zh_backup.jsonl`，`t5_cache/` 里有每句的嵌入；`tasks.parquet` 已被改成纯编号，缓存里另有 "0"–"4" 的嵌入是后来生成的，不是训练用的）。右手拿方口高杯倒，左手拿目标杯；160 条灰色粗口杯、160 条蓝色杯子。
- **推理和仿真都在 `5090-6`**（`rtx5090-180`、`5090-2` 的卡被 `wuruihan` 的 `gpu_hold` 占满）：模型、`wallx` 环境、`/root/miniconda3`（只有 base + `RoboDojo`）、Isaac 缓存（`~/.cache/ov`、`~/.local/share/ov`、`~/.nv`）、可编辑安装的 `office-beans-100-20261019/third_party` 及其 `.git/modules` 都经 `rtx5090-180` 走内网拷到同路径（`/home/work`、`/root/miniconda3` 是指向 `/data/motus-eval-20261023/` 的软链接）；运行目录 `5090-6:/data/robodojo-runs/motus-lab-beans-20261023/`。服务端 tmux `motus380-8111`（GPU 2，`127.0.0.1:8111`，`run_server380.sh`），一个服务端可供多路仿真（锁只包推理），请求里的 `prompt` 切换指令；仿真 `run_policy3.sh`（GPU 3、GPU 2）。
- **对齐**（脚本和中间结果在本机 `output/motus_lab_eval_20261023/eps380_align/`，不入库）：
  - 站位：头部画面桌子轮廓拟合（`fit_stand.py`，1.3 px）→ 机器人比 `g1d_lab` 后退 20.1 cm、左移 5.8 cm，升降柱 0（真机读数约 0）；新机器人配置 `g1d_lab_eps380`，env 配置 `g1d_lab_beans_eps380`。380 条里只有 37 条是这个站位（`stand_cluster.py` 按首帧桌子轮廓分），只从这些里取布局。
  - 桌高：头部拟合说 0.865 m，但真机手最低到 0.845 m、腕部相机桌沿说 0.775 m、左手抓灰杯要落在杯身上约 0.80–0.85 m，互相矛盾（单视角尺度不可测；头部相机外参和标定包 `g1d_calib_toolkit` 一致，关节零位偏差 < 0.6°）。取 0.83 m（布局里 `table_lift`）；0.865 时仿真手在 2.5 s 被桌面挡住（`compare_tcp.py`）。**要准需要现场卷尺量桌高、底座到桌沿距离、桌子尺寸。**
  - 杯位：各真机回合左右夹爪开始闭合那一帧的 FK 夹持点，两杯偏航 0；起始姿态：各回合自己的首帧（`remote_policy.py --init-joints`，`--settle-steps 45` 让豆子落稳）。
  - 杯子：目标杯按对应回合换成灰杯 `plastic_cup/00001`（Ø66×89 mm，烟灰透明）或蓝杯 `plastic_cup/00002`（杯口 72、杯底约 48、高 99 mm，不透明锥形），都按真机头部画面量（`measure_cups.py`），`make_water_cup.py --gray/--blue` 生成，只装在 5090-6 运行目录的资产覆盖层，**未装共享库**。高杯豆子 1740 颗（真机 ep0 装到 131 mm、85%；672 颗只到 50 mm），椭球顶部必须低于杯口，否则会弹出几颗、开局检查不过。
  - 判据：目标杯是圆杯时，插件按圆柱 / 锥形杯腔计数（`collect_office_beans.in_round_cavity`，布局可写 `cavity`）。
- **夹爪两指联动（G1-D 默认行为改变）**：真机 Dex1 两指同一电机对称开合，仿真里 URDF 的 mimic 导入时丢了（两指独立 PD），夹偏的杯子会停在先接触的一侧。试过 `PhysxMimicJointAPI`（API 挂上了但在 GPU 管线不生效，已撤回）；改为控制层联动：`robot_class/g1d.py` 的 `finger_coupling = 2 mm`，`robot_manager.control_robot` 每个物理步把闭合方向的两指目标限制在较慢那根 + 2 mm 以内（20 N 推力）。验证：空夹两指差 < 0.001 mm、闭合 10 步；回合中夹杯两指差中位数 < 0.1 mm（`remote_policy` 轨迹新增 `fingers`）。**已有的 G1-D 仿真数据是两指独立时采的。**
- **结果**（seed 14：12 条灰杯回合 + 8 条蓝杯回合，各用自己的指令，平滑 σ2 / 块间 4，64 步块）：任务判据、严格判据都是 0/20；3 个回合开局豆子已洒（起始手离高杯太近）。灰杯 10 个有效回合里 6 个有豆子进杯，共 1523 颗（最多 575），洒 6924；蓝杯 7 个有效回合只有 1 个进杯（53 颗），其余基本不倒。两句指令都是"倒半杯"，而任务判据和严格判据要求全倒，判据和指令不一致。之前几轮（标准布局、eps222、未对齐）都是 0 颗进杯。
- **验证**：本机 `check.sh` 52 passed 1 skipped（新增圆杯 / 锥形杯腔单测）；GPU 上只在 `5090-6` 跑了夹爪空夹探针（`scripts/g1d/gripper_probe.py` 只在运行目录）和上面的评测，没有重跑脚本专家或采集。
- **腕部相机"穿模"（10-25）**：原因是 `DEX1_RGB` 的近裁剪 3 cm，拿着的杯壁离镜头约 2 cm 被裁掉，看起来像镜头钻进杯里（物理上没有：镜头在杯口外上方，外壳有 70 个碰撞网格）。3 cm 是为了挡住镜头前 10–12 mm 的实心镜头罩（`housing_visual`，真机上是开孔的；1 cm 近裁剪时整块黑盘挡在画面中央）。改为：`robot_config/g1d.py` 生成时把两手 `housing_visual` 设为不渲染（碰撞保留），近裁剪 1 cm；画面底边仍露出一点相机机身（19–22 mm），没隐藏，因为头部相机要看到它。中间试过把灰杯换成不折射材质（v2），用户觉得不如原来真实，已恢复原来的折射玻璃。
- **三轮 seed 14**（灰杯回合，进杯 / 洒出合计）：v1 玻璃 + 近裁剪 3 cm：1523 / 6924；v2 不折射：958 / 9877；v3 玻璃 + 近裁剪 1 cm（`eps380_seed14_v3`）：1119 / 6067（9 个有效回合）。蓝杯三轮都基本不倒。同一布局轮间差别很大（单次运行）。目前最干净的一回合是 v3 布局 7（真机 ep134）：进杯 410、洒 23。
- **没做**：每布局只跑 1 次（方差大，比较要重复）；"倒半杯"的判据还没写进插件；共享库没装新杯子和布局；`remote_policy.py` 的初始化路径没有单测；夹爪联动后没回归其他 G1-D 任务。

### G1-D 夹爪开合速度按真机限速（2026-10-23，`chongzheng/robot-g1d-gripper-speed`）

- **起因**（OpenWAM 深圳倒豆子评测时用户发现）：仿真夹爪合得比真机快。统计 30 Hz 数据里开度从离开张开位到停住的帧数：深圳仿真 500 条中位数 2 帧（0.07 s），峰值每帧 0.149 个行程；真机 G1D 遥操作的硬杯任务（PourBeans、PourBeansPlus、PickKettle）6–8 帧（0.20–0.27 s），峰值约每帧 0.048 个行程，软物体（毛绒、瓶子）30–46 帧。
- **原因**：仿真只受 URDF 的 0.2 m/s（每指）限速，两指合拢约 400 mm/s，等于 Dex1-1 官方最快档（全行程最短 0.24 s，速度可调 50–375 mm/s）；真机控制器每步把目标裁到当前位置附近（遥操作 ±0.18 rad 再加平滑，见「剩余事项」的真机设定），实际约每指 0.064 m/s（0.048 × 44.5 mm × 30）。
- **改动**：`env/robot_manager/robot_config/g1d.py` 夹爪执行器加 `velocity_limit_sim=0.064`（桌面版、移动版共用）；README 控制对齐一节注明。刚度、力上限没动（PR #24 另改刚度 3.6e4 / 55 N，与本改动相邻，合并时只需保留两边）。
- **验证**：本机 `scripts/check.sh` 通过（41 passed，1 skipped）。`5090-2` 隔离目录 `/data/robodojo-runs/gripper-speed-20261023/{old,new}`（代码取自生成深圳数据的 `1d39c9d`，new 只多这一行），`g1d_pour_beans_cup_or_mug` / `g1d_shenzhen_lab_beans_collect` 种子 500 布局 0–7 的专家采集：通过 6/8 对 6/8（同一批布局通过），合爪中位数 2 帧 → 5 帧（0.17 s），比真机 6–8 帧仍略快（真机还有平滑滤波）。
- **影响**：已有数据集（办公室 100 条 ×2、深圳 500 条）都是旧速度采的，不改；新采的数据用新速度。用旧数据训练的策略在新速度下评测会更早抬手，需要时再测。

### 农夫山泉塑料瓶 `plastic_bottle`（2026-10-23，分支 `z/objects-plastic-bottle` → `chongzheng/objects-plastic-bottle-cap`）

- 平台建模任务 `real2sim/objects/Clutter/plastic_bottle/00000/spec.json`（徐鹤鸣 10-23 登记）。脚本 `scripts/objects/make_plastic_bottle.py` 生成本体和 5 个泛化变体 `00001–00005`（`metadata.json` 写 `variant_of`）。Clutter 物体经同一个 `RigidObject` 加载（`layout_manager.py` 的 `type: cluttered`，干扰物也是这样放的），所以 Clutter 版必须是单刚体。
- 用户 10-23 补充：总高 227 mm（不含盖）；登记的 328 g 含水，按空瓶 18 g 建模（算作含盖）；开口直径指外径。**平台登记里质量还是 328 g**，要在平台改成 18 g 并加「总高」，否则平台的质量核对不过；加了「总高」后在 `save()` 的 `measurements_mm` 里补同名键。
- **加盖、贴图标签（用户 10-23 下午：瓶身没贴图太假，要盖子，最好能拧）**：
  - 标签：`scripts/objects/bottle_label.py`（只依赖 numpy + PIL）程序绘制环绕贴图：照实拍的红白版式画品牌字、山水图、成分表、条码、细字、二维码；变体是虚构品牌（清泉、山涧、橙动、汽泡、果园）。贴图打进 usdz（`textures/label.png`），标签网格带 faceVarying UV，OmniPBR `diffuse_texture`。需要中文字体：`5090-2` 系统里没有，用 `apt-get download fonts-noto-cjk && dpkg -x` 解压到运行目录，`CJK_FONT_DIR` 指过去（本次在 `/data/robodojo-runs/plastic-bottle-cap-20261023/fonts/x/usr/share/fonts/opentype/noto`）；Mac 上自动用系统黑体 / 宋体。
  - 盖子：所有瓶子加竖纹螺旋盖（防盗环、圆角顶），尺寸照片估计（本体外径 33 mm、高 16.4 mm，带盖总高 228.5 mm）。Clutter 版盖子并进瓶身刚体，碰撞体多一个 24 边圆柱；`visual.color_parts` 改成 `["cap"]`，`rt_color` 只换盖子颜色（标签是贴图，换成纯色就白画了）。
  - 能拧：同一次运行另写 `Assets/Object/RoboDojo/Articulation/plastic_bottle/0000{0..5}`，经 `ArticulationObject` 加载。结构：`/root/body`（挂 ArticulationRootAPI，`fix_root_link` 要求它在第一个连杆上）→ `cap_twist` 旋转关节（0–720°，正向 = 从上看逆时针 = 拧开，阻尼驱动 3e-4 N·m·s/°）→ `nut` 连杆 → `cap_lift` 棱柱关节（PhysxMimicJointAPI 跟随 twist，每圈升 2.7 mm 螺距）→ `/root/cap`。盖子和瓶身碰撞用 FilteredPairs 关掉。拧到 720° 停住，盖子不会脱离瓶身（关节物体里做不到真的拿下来）。`metadata.json` 的 `articulation` 段写了两个关节开 / 关的位置（rad、m）。
- 验证（`5090-2` 隔离目录 `/data/robodojo-runs/plastic-bottle-cap-20261023/`，`run.sh` 一键重跑；本机 `bash scripts/check.sh` 通过，ruff 0.11.7 三个脚本全过）：
  - `measurements_mm` 开口直径 29.8、底部直径 64.7，误差 0；
  - `check_object.py` Clutter 六件全部 OK（倾角 0°）；
  - 新脚本 `scripts/objects/check_bottle_cap.py`（CPU 物理，和 TaskEnv 默认一致；GPU 管线下 `SingleArticulation.dof_properties` 会报 cuda tensor 转 numpy 的错）：六件自由落地都直立、关节保持 0；固定底座、给 `cap_twist` 速度目标 π rad/s，六件都转到 12.566 rad、`cap_lift` 5.40 mm，反转回到 0；
  - 新渲染图和 `check.json` 已同步到部署机 `real2sim/objects/Clutter/plastic_bottle/0000{0..5}/preview/`，平台上能看到带盖带标签的样子。
- **已装共享资产库**（用户 10-23 同意）：把隔离目录 `ovl/` 里验证过的产物拷到 `/data/robodojo-assets/Assets/Object/RoboDojo/{Clutter,Articulation}/plastic_bottle/`，`diff -r` 一致。两处都是新目录，没覆盖任何东西，所以没做备份。12 件的 `metadata.json`、`description.json` 也手动放进了平台镜像 `/root/RoboDojo_assets/Assets` 的同一路径（整体重刷镜像时会被删，重刷要从 `5090-2` 共享库拉，不再从 21196）。没改 `Clutter/clutter.yml`；`prepare_bean_pour_layouts.py` 扫目录选干扰物，以后重新生成布局时这 6 个瓶子会进候选，已有布局不受影响。
- 未做：`rt_scale`、`rt_color` 要在任务层 `build_asset.py` 的 `RANDOMIZE` 打开；没有拧盖任务，也没验证 Dex1-1 夹爪真能拧动（盖子外径 33 mm，夹爪能夹住，但要靠转腕，阻尼和是否需要摩擦得在任务里调）；登记里「去盖、中空」的要求已被用户新要求取代，平台登记文本没改。

### 真机 Motus 倒豆模型在上海实验室的仿真评测（2026-10-23，`chongzheng/eval-motus-lab-beans`）

- **用户要求**：测 ModelScope `Vincia/WanVlmMask-G1DPourBeansGenEps222-AbsQpos16-30000` 在上海实验室（`g1d_lab`）仿真里倒豆子的成功率，只用量杯，不加干扰物。推理代码在 `rtx5090-180`（端口 34134，内网 `192.168.0.180`）的 `/home/work/wenjj/InferenceMotusV2`。
- **模型**：Motus（Wan2.2-TI2V-5B + Qwen3-VL-2B），从 380 条的 checkpoint 出发，用 222 条**真机**"倒豆子"数据后训练 3 万步；16 维绝对关节位置 qpos（内部顺序 [L7, LG, R7, RG]），每块 16 步、30 Hz；头部左眼加两个腕部相机拼成 T 形 384×320；指令只有"倒豆子"（带 T5 缓存）。权重已在服务器 `/home/work/wenjj/ckpt/` 下，预训练模型在 `/home/work/cache/wx1469573/pretrained_models/`；eps222 训练集在服务器上已经不存在。`/home/work` 盘 100% 满，自己的文件放根分区。
- **做法**（不改 InferenceMotusV2）：
  - 服务端 `rtx5090-180:/root/motus-sim-eval-20261023/serve_motus_sim.py`（本机副本在 `output/motus_lab_eval_20261023/`）：包装 `MotusV2PolicyAdapter`，按真机 `inference_motusv2_PourBeans.sh` 的串行路径调用（5 步去噪、插值 1、不开 RTC），协议同 OpenWAM 的 `serve_g1d.py`；Python 用 `/home/work/wenjj/envs/wallx`，要加 `PYTHONNOUSERSITE=1`（否则 `/root/.local` 的 torchvision 冲突）。每个实例 20 GB，加载约 2 分钟，单次推理约 0.63 s。`run_server.sh <gpu> <port>`，tmux `motus-sim-<port>`，已全部停掉。
  - 仿真端 `5090-2:/data/robodojo-runs/motus-lab-beans-20261023/`：入库 `scripts/g1d/remote_policy.py`（原来只在 OpenWAM 运行目录，原样收入）和 `env_cfg/g1d_lab_beans_collect.yml`（实验室 + 1/600 s）；`Assets/` 是 `lab-furniture-install-20261022-085858` 的硬链接副本（那份机器人 USD 按当前代码重建、在 `g1d_lab` 用脚本专家验证过；共享库的 `Robots/g1d` 和它不同），`Eval_Layout` 单独复制。两台机器内网直连。
  - 核对过的对齐：真机图像是 RGB（`process_images_and_observations` 做了 BGR→RGB），仿真也是；真机夹爪 0 闭合到 5.4 全开，夹住量杯读约 4.1–4.5，仿真夹住量杯实测开度约 0.75（≈4.05），线性换算一致；真机数据里腕部相机没有左右互换。没对齐的：真机起始姿态是双臂下垂（例如肘部约 −0.3），仿真默认肘部 −1.0、夹爪贴近头部相机。
- **结果**（seed 0 的 20 个布局各 1 次；`build_asset.py` 的标准布局：左手倒、两杯 45° 偏航、672 颗豆子、无干扰物；步数上限 1200）：任务判据 0/20，严格判据 0/20，矮杯里 0 颗。7 个回合碰洒了豆子（共 178 颗，最多 98 颗，是高杯被碰倒）。失败模式每个回合都一样：左手伸向高杯后夹爪闭合在空处（开度 < 0.5 持续 537–1098 帧），从来没有夹住过杯子；右手从不闭合。`_result.json` 三份，`eval_time` 合计 20。逐回合 JSON、轨迹 npz 和截图在本机 `output/motus_lab_eval_20261023/`。
- **验证**：本机 `check.sh` 41 passed 1 skipped（`test_server.py` 的 `g1d_lab` 现在对应两个 env 配置）；单回合探针后再跑全量，三路并行（服务端 GPU 1/4/5，仿真 5090-2 的 GPU 2 两路、GPU 7 一路），约 85 分钟。
- **没做**：每个布局只跑了 1 次（SKILL 要求 3 次；结果是 0 颗入杯，重复意义不大）；没试真机起始姿态、10 步去噪、夹爪阈值等变体；没有和脚本专家在同一批 20 个布局上对照（10-22 只验证过布局 0）。

### 场景中文名（2026-10-23，直接推 `main`）

- 用户要求所有场景都显示中文名。五个重建场景的 `scene_spec.json` 加 `name`：办公室升降桌、茶水间吧台、上海实验室（10-23 由公司实验室改名）、学校实验室绿幕桌、深圳实验室（同登记名）；平台扫描读它，卡片标题用中文名、下面一行小字是目录名。显示优先级：登记名 > `scene_spec.json` / 导入场景 `platform.json` / RoboDojo 自带场景的名字 > 目录名。给 coding agent 的建模任务文本和 SKILL 都要求新场景在 `scene_spec.json` 写 `name`。验证：`check.sh` 42 passed（`test_repo_scan` 断言五个场景都有名字）。

### 研究资产入库 + 界面按 UI UX Pro Max 优化（2026-10-22，直接推 `main`）

- **用户要求**：用 UI UX Pro Max skill 优化「研究资产」页；用户选定先把这块入库再改（它原来只在部署机上，是杨开元会话未提交的改动，见下一节）。
- **入库**：部署机工作区的平台改动（`prototype` 类型和扫描、研究资产页，以及同批的"导入的仿真场景"卡片和任务 `implementation` 进展显示，数据不存在时不显示）、`real2sim/prototypes/` 的元数据 / 文档 / 校验 JSON、`scripts/prototypes/`；`preview/`（图、视频、15 MB GLB）照 `.gitignore` 不入库，部署机上原样保留。
- **界面**（skill 推荐的模式：画面优先 + 按类别筛选，避免"层级弱、无筛选"；它推荐的衬线字体和学术配色没用，保持平台统一风格）：顶部搜索 + 分类分段按钮（带数量）；按「官方外形参考 / 柔性数值原型 / 待建模实物」分段，每段一句说明这类是什么、缺什么；卡片统一封面底色，封面角标 3D / 视频数，状态用图标 + 短标签（不只靠颜色）再附完整状态句，摘要限三行，底部「已核对 N · 待完成 N · 记录 N」；没图的卡片封面压成一条"还没有模型或图片"。抽屉：顶部状态、摘要、3D、预览图、视频网格（带文件名）、能力核对拆成「已核对」和「未完成 / 待核对」两组（按结论里有没有"未 / 待 / 无 / 候选 / 不同 / 非实测"分）、接下来要做、来源、检查记录按钮。导航图标改成和物体资产不同的 `layers`。
- **部署**（21:57）：入库时发现部署机上 5 个研究资产文件 21:51 又被那边的会话更新（软块 Isaac FEM 检查等），另补提交 `e02c2e6` 收进最新版再部署。部署机快进到 `e02c2e6`：已入库且内容逐字节一致的未跟踪文件先删再快进，`preview/` 不动；平台两文件不再是未提交改动；HANDOFF 合并时保留了部署机新增的两节绿桌任务笔记（刘小凡），删掉了重复的研究资产原文。备份 `.cache/deploy-ra-20261022-215710/`（含未提交改动 patch 和研究资产目录打包）。部署机上还有别的会话未入库的 `real2sim/scenes/g1d_green_table*`、`real2sim/tasks/g1d_green_table_five_stage`、`real2sim/tasks/g1d_behavior_pick_place_20261022`，没动。重启后部署机 `test_server.py` 8 项通过。
- **验证**：本机 `check.sh` 42 passed（新增 `test_prototypes`：七项都在、都不进任务、检查记录不能越出资产目录）；`scripts/prototypes/test_assets.py` 3 passed 2 skipped；本机浏览器看了列表、筛选、搜索、无结果、抽屉。

### 极光 Lite、通用法兰与柔性研究资产同步（2026-10-22，杨开元会话；原文取自部署机 HANDOFF，10-22 晚入库）

- 用户授权先核对官方模型、传感器及法兰，再同步到平台。定向部署本机独立分支提交 `ac31ff5`：平台新增 `prototype` / "研究资产"页，7项：极光Lite、通用法兰、布片、软块、长条拉链布袋、塑料包装袋、线缆；不进入任务对象/机器人候选。最近操作署名"杨开元（agent 代更新）"。
- 当前官方Aurora STEP与本地原件逐字节同源；USD/MJCF为静态整体几何，无运动/碰撞指垫或视触觉。CAD内G1-WS与当前单独WS模型版本名不同；无实机序列/SDK/逐设备标定。小面缺失和CAD包围盒/官网标称差异保留待核。
- 用户kaiyuan2提供的通用法兰与官网字节不同，但BRep双向差体积均为0，外径68、厚22.5mm与图纸一致。未取得G1-D腕端接口图/孔位与固定变换，没有套用旧Dex1安装或替换机器人。
- 布片和软块为已跑过独立数值测试的原型；袋/线缆仅reference登记、无原图文件及几何模型，明确待建模。厂商原件/派生USD、STL与MJCF放 `/data/robodojo-assets/research/yangkaiyuan-20261022/`，25文件约141MB，逐文件hash核对，目录只供root读取。没有安装共享Assets或修改默认夹爪/训练。
- 批次 `/data/robodojo-runs/research-assets-sync-20261022/`：`deployment.json`、`server_runtime_check.json`、`private_manifest.json`；备份 `backup-20261022-122100/`。
- 下一步：取得G1-D腕端安装接口和实机传感器序列/SDK标定，验证安装、运动、指垫接触/触觉后再考虑任务接入；三个实物参考仍需原图与尺寸/材料采集。

### 场景换材质 + 升降桌（2026-10-22，直接推 `main`）

- **用户要求**：场景建好后提取地板、墙面、桌面材质，每个场景可选别的材质替换；桌子都是升降桌，可调高度。用户选定：平台固定组合 + 数据生成时随机两层都做；材质库 = 场景提取 + 资产库 504 个 MDL；**调桌高时机器人不动**（站位和升降柱不变，测高度泛化）。
- **提取** `scripts/scenes/scene_parts.py`（usd-core，本机跑）→ 各场景 `usd/parts.json`：按形状找地板（顶面 z≈0 的水平网格）、墙面（沿房间轮廓高于 1.5 m，排除玻璃 / 门 / 框）、桌面（桌子分组里顶面 = top_z 的薄网格），记材质和每个网格的 UV 尺度；升降：伸缩接缝（build_params `legs.split_z`，没有就取半高）以上的网格上移，跨接缝或止于接缝的拉伸；桌上的场景物体跟着上移。五个场景都提取到三类表面；吧台 `real_scene2_counter` 是落地柜，标为不升降。办公室墙面只剩一面实墙（其余是玻璃隔断和窗）。
- **材质库** `real2sim/materials/library.json`（入库）：523 个 = 19 个场景材质 + 504 个 MDL，按名字分 12 类；按表面过滤（用户 18:53 指出地板和墙面能选到同样的材质）：`appearance.ROLE_CATEGORIES` 规定地板（木材 / 瓷砖 / 石材 / 织物 / 塑料）、墙面（涂料 / 瓷砖 / 石材 / 木材 / 纸 / 织物 / 塑料）、桌面（木材 / 石材 / 塑料 / 金属 / 玻璃 / 瓷砖）可用的类别，场景提取的材质只给原来的表面，室外和"其他"（轮胎、反光片、屏幕、水）都不给；`/api/materials` 每项带 `roles`，选择器按它过滤，保存和 `appearance.py` 都按同一规则拒绝；可选数量地板 242、墙面 279、桌面 354；缩略图 `real2sim/materials/preview/`（375 张，不入库，部署机要同步）。在 5090-2 用共享库 `Material/` 生成（读图要 4–5 分钟）。
- **运行时** `env/scene_manager/objects/room_overrides.py`，`Room` 加载后调用（只有布局 Room 带 `appearance` / `table_lift` 时）：建 UsdPreviewSurface（贴图按原真实重复尺寸缩放 UV）或 MDL（OmniPBR 世界坐标投影，每 1 m 重复）并换绑；桌子网格加最外层变换（上移或按底部拉伸），在 PhysX 解析前完成。不改 Room 资产，所以不用动共享库。
- **布局** `scripts/scenes/appearance.py`：读 `parts.json` + 平台 `appearance.json` + 材质库，把选择写进布局 Room（`appearance`、`table_lift`、`appearance_choice`、`table_height`），物体随桌面平移（按当前 `table_height` 算差，重复应用不会累加）；`--randomize --seed` 时有随机池的部分每个布局按文件名可复现地抽。`build_asset.build_layouts` 在场景有 `appearance.json` 时自动套固定设置（没有就和以前完全一样）。
- **平台**：`/api/materials`；场景扫描带 `parts`、`appearance`；建好的场景抽屉加「外观与桌高」：每类表面一个固定替换（单选）和随机池（多选，可含原材质），复用任务向导的搜索选择器（缩略图、悬停预览、按类别中文名搜）；固定桌高、随机桌高范围（限行程 0.62–1.27 m）。保存时服务端校验材质 id、行程、不升降的场景，再写 `appearance.json`（全空则删除）。
- **3D 预览**（用户随后要求：Web 3D 预览加换地板、墙面、灯光、桌板）：抽屉 3D 预览下方加控制面板：地板 / 墙面 / 桌面各一个材质选择器（同一个搜索选择器），桌高滑块（按 `parts.json` 上移、拉伸同一批网格；预览模型里桌上的摆件按位置识别后一起上移，仿真 Room 里没有这些摆件），灯光亮度、色温、主光方向。MDL 用底色缩略图近似（1 m 重复），没有 UV 的网格（办公室桌面）现场按法线投影生成米制 UV。「设为固定设置」把预览选择填进「外观与桌高」（再保存才写 `appearance.json`）；「载入固定设置」反向。灯光只影响预览，没写进场景（仿真灯光在 USD 里）。
- **验证**：本机 `check.sh` 40 passed（`test_appearance.py` 4 项、`test_server.py` 新增外观设置校验）。5090-2 隔离目录 `/data/robodojo-runs/scene-appearance-20261022-1807/`（资产覆盖层：只有 `Eval_Layout/RoboDojo/g1d_lab` 是新目录，其余软链共享库，未改共享库），`g1d_lab` 布局目录 7（地板 MDL 橡木、墙深圳墙色、桌面 MDL 大理石、桌高 0.90）和 8（地板吧台水磨石贴图、墙实验室北墙照片、桌面 MDL 桃花心木、桌高 0.70），拾取、叠块各 2 回合：画面里材质都换上、桌子升降对、物体停在新桌面上、无 PhysX 报错；成功率 0.90：叠块 0/2、拾取 0/2；0.70：叠块 1/2、拾取 0/2；原布局对照：叠块 2/2、拾取 1/2（机器人不随桌高变，脚本专家按原桌高调）。第一次在 GPU 4 上跑报 PhysX GPU 内核启动失败，GPU 4 当时被别人占到 30/32 GB，换 GPU 5 后同样布局无报错。平台本机起服务用浏览器走了一遍：选材质、保存、刷新后保留、3D 预览换材质 / 灯光 / 桌高（实验室、办公室）。
- **没做 / 风险**：材质缩略图有 172 个 MDL 没有（只有打包通道图或没有底色图），选择器里显示图标、预览里用灰色；场景提取的贴图材质 UV 尺度换到别的网格上是按"每米 UV"换算的，照片墙贴到别的墙上会被拉伸重复，只适合做测试（实验室四面墙 10-23 起已是纯色）；`appearance.json` 的随机池还没接到 `run_batch.py`，采集前要手动对布局目录跑 `appearance.py --randomize`；共享库评测布局没有重新生成（各场景都还没有 `appearance.json`）。
- **部署**（18:47）：`5090-2:/root/RoboDojo` 快进到 `ea2ea54`，做法同下面「删除场景」（另一会话未提交的平台改动和 HANDOFF 三方合并无冲突，合并前备份 `.cache/deploy-overlap-20261022-184728/`），缩略图拷进 `real2sim/materials/preview/`，重启后部署机 `test_server.py` 7 项通过。注意部署机上学校场景有另一会话未提交的几何改动（U 形绿幕），而 `parts.json` 是按仓库版本提取的，那边入库后要重跑 `scene_parts.py`。
- **文档**：`real2sim/scenes/SKILL.md`「换材质和升降桌」+ 接入步骤 4；CONTRACT「仿真配置」加一条：外观和桌高随布局记录，评估要用同样设置的布局。

### 数采平台：RoboDojo 自带场景（2026-10-22，直接推 `main`）

- **用户要求**：把 RoboDojo 自身的场景也放进场景重建页。
- **做法**：`scan_benchmark_scenes` 读 `env_cfg/scene/*.yml`（标准库逐行解析），记为 `robodojo_default`、`robodojo_conveyor`（`auto.source = "robodojo"`）：房间、桌子尺寸 / 高度 / 材质、HDR 背景，以及按 `_task.yml` 的 `scene_config` 选用它的上游任务（default 52 个，conveyor 2 个）。场景页在孪生卡片下面单列「RoboDojo 基准场景」，抽屉只读（配置、任务链接、重渲染命令），没有验收和删除（服务端 409）。总览的验收计数和 G1-D 任务向导的场景选择器不含它们。
- **封面**：`render_scenes.py` 现在也接受 `env_cfg/scene/<name>.yml`，用环境自己的 `Room` / `Table` / `Background` 类从 `Assets/` 生成，输出 `real2sim/benchmark_scenes/<name>/preview/render/sim.jpg`（`preview/` 不入库）。`5090-2` 隔离目录 `/data/robodojo-runs/bench-scene-render-20261022-1359/`（GPU 6，资产软链共享库只读）两个都退出码 0；default 是悬空桌板（上游桌子本来就只有桌面），conveyor 是空房间（传送带由任务生成）。
- **验证**：`test_server.py` 新增扫描断言（桌高 0.765、`random: False` 解析成布尔、conveyor 两个任务、无 G1-D 任务）和删除 409；本机 `check.sh` 35 passed；本机起服务用浏览器看了场景页和抽屉。
- **部署**（14:05）：`5090-2:/root/RoboDojo` 快进到 `ed49a76`，做法同下面「删除场景」：另一会话未提交的平台改动和 HANDOFF 三方合并无冲突（合并前备份 `.cache/deploy-overlap-20261022-140459/`）；两张封面拷进 `real2sim/benchmark_scenes/`；重启后扫描 8 个场景（含两个基准场景）、研究资产 7 项，部署机 `test_server.py` 6 项通过。

### 榜单基线：OpenWAM、pi0.5 官方 checkpoint 全量评测（2026-10-22，进行中，没改仓库代码）

- **20 天计划**：① 基线 + 失败归类；② 把 `scripts/datagen` 推广到 dual X5（CONTRACT 补 X5 语义），Coding Agent 按"差距 × 好写程度"给任务写专家（特权状态 + cuRobo，验收严于 `run_reward`）；③ 第 1 轮数据 → dsw-4 微调 → 内部验证集评测；④ 两轮对抗：训练分布内大范围采样找失败、聚类、在失败附近生成难例，加 DAgger 式恢复数据；⑤ 官方 seed 终评。官方评测布局（`Eval_Layout/RoboDojo/arx_x5/0`）只在基线和终评各用一次，迭代看内部留出集。
- **关键事实**：
  - 官方训练数据 = HF 数据集 `RoboDojo-Benchmark/RoboDojo` 的 `data/RoboDojo/<任务>/arx_x5/data/`，34 个基础任务各 100 条（单任务 28–46 GB，共约 1.3 TB）；dsw-4 已有完整副本 `/mnt/data/datasets/RoboDojo`（另有 `RoboDojo_ee_lerobot`）。
  - **54 个榜单任务里 20 个没有官方数据**：12 个 `_random` 变体，加 `align_blocks`、`classify_objects_by_language`、`general_pickup`、`pick_from_conveyor_by_image`、`pour_by_language`、`solve_equation`、`stack_blocks_by_language`、`store_tools_in_toolbox`。这是自生成数据最大的抓手。
  - 官方 checkpoint 也在同一 HF 数据集的 `ckpt/RoboDojo/<模型>/`：pi0.5 是 `Pi_05/RoboDojo-sim-arx_x5-joint-{0,1,2}/59999`（joint）；OpenWAM 是模型仓库 `OpenWAM/OpenWAM-Alpha-Sim-RoboDojo`（`checkpoint_step_60000`，24.8 GB，ee）。
  - 仓库里没有任何榜单任务的脚本专家，只有 `env/planner_manager/curobo_planner.py`。
- **运行目录** `5090-2:/data/robodojo-runs/leaderboard-baseline-20261022/`：代码是本机 `a694da5` 的 `git archive`（`REVISION`）加本机 XPolicyLab `53c5da5`（rsync），`third_party` 软链接到 `office-beans-random-20261019`。`Assets/` 是 HF 官方 Assets 的干净副本（15365 个文件，经 hf-mirror 逐文件下载，最后 521 个从 dsw-4 经本机中转），不是 `/data/robodojo-assets` 共享库（那份有 G1-D 改动）；下载后跑过 `utils/update_embodiment_config_path.py`（不跑会缺 `Robots/x5/curobo.yml`，而 `robodojo.sh eval` 照样返回 0）。checkpoint 在 `ckpt/`，软链接进两个策略的 `checkpoints/`。
- **环境（5090-2 上新增）**：`openwam-bench`（克隆 `openwam`，再装 vendored OpenWAM；原 `openwam` 指向 G1-D 分叉，给真机服务用，没动）；pi0.5 的 uv 环境在运行目录 `XPolicyLab/policy/Pi_05/openpi/.venv`（JAX 0.5.3，uv 在 `.uvtool/`，依赖经本机 `ssh -R` SOCKS 隧道装，隧道已关）；tokenizer 预置在 `~/.cache/openpi/big_vision/`；conda base 装了 `pyyaml`（Pi_05 服务端脚本用 base python 读 yaml）。Isaac 要 `OMNI_KIT_ACCEPT_EULA=YES`（`smoke_one.sh`、`bench.sh` 已设）。
- **下载坑**：5090-2 连不上 huggingface.co、GitHub、PyPI。hf-mirror 要 `HF_HUB_DISABLE_XET=1`；`snapshot_download` 和超过 1000 个文件的 `list_repo_tree` 会卡住（分页链接指回 huggingface.co）；git LFS 经镜像全部失败。可行的是按文件列表 `hf_hub_download`（`dl_prefix.py --list`）。
- **验证**：两个模型 `stack_bowls` 各 1 回合：OpenWAM 成功（314 s），pi0.5 成功（193 s），`_result.json` `eval_time` 1。
- **全量评测（13:40 启动）**：`bench.sh` → `robodojo.sh benchmark --eval-num native --tasks-file leaderboard_tasks.txt`（54 个任务，去掉 `g1d_*`）。OpenWAM run id `baseline_openwam_20261022`，策略 GPU 0/2/3，仿真 GPU 4/5/6（策略 25 GB，不能和 Isaac 同卡），预计每组约 16 h；pi0.5 run id `baseline_pi05_20261022`，GPU 7 单卡串行，实测 `align_blocks` 50 回合约 25 min，全量约 22 h。汇总在 `smoke_results/<run id>.md`，日志 `logs/bench_*.log`。GPU 1 是 `owam-server`（另一会话）。
- **16:35 按用户要求停止**（两个 `bench.sh` 会话组和 4 个残留 Isaac 客户端都已结束，GPU 0、2–7 释放，`owam-server` 未动）。停止时完整跑完的任务（成功率 / 回合）：OpenWAM `imitate_sorting_sequence` 0/50、`pour_by_language` 0/50；pi0.5 `align_blocks` 0/50、`arrange_largest_number` 0/25、`arrange_largest_number_random` 0/25、`build_tower` 0.48/50。中途停下的（`_result.json` 只有部分回合，不能当基线）：OpenWAM `play_tic_tac_toe` 0.1/40、`classify_objects_by_language` 0/30、`play_stacking_toy` 0/20；pi0.5 `classify_objects` 0.1/10。续跑：pi0.5 是串行模式，每个任务写一次 `smoke_results/baseline_pi05_20261022.json`（已有 4 个 PASS），同一 `bench.sh` 加 `--resume` 即可跳过；OpenWAM 是并行模式，summary 只在全部结束时写，停止时没有生成，`--resume` 不起作用，要从 `leaderboard_tasks.txt` 去掉已完成的 2 个任务另做任务列表。中途停下的任务都会整任务重跑。

### 数采平台：物体删除（2026-10-24，`chongzheng/object-delete`）

- **问题**：物体抽屉只有「删除登记」，被任务用到的物体根本没按钮；而且只删 `spec.json`，`real2sim/objects/<id>/` 下的照片和渲染图还在，扫描会把物体又列出来。
- **做法**：`DELETE /api/items?kind=object` 整目录删除（登记、照片、渲染图）；被任务使用、有泛化变体、有生成脚本或已在共享资产库的物体回 409（这类物体在代码和共享库里，要在仓库删）。抽屉按钮改名「删除物体」，上述情况显示为不可点并在悬停提示里写原因。只有管理员可以删（非管理员回 403，抽屉里不显示按钮），和删除场景一致。
- **验证**：`object_delete_blocker` 五种情形单测、前端脚本 `node --check`；没有端到端点击验证，`ruff` 本机未装所以没跑 `check.sh` 的 lint 段。

### 数采平台：删除权限与失败回滚（2026-10-25，`chongzheng/object-delete`）

- **审查发现**：成员直接调 `DELETE /api/items` 就能删本体、任务、评测登记（服务端只拦了场景和物体）；输入框保存失败后界面仍显示未保存的值；`removeDoc`、`unregisterTask` 删除失败没有提示。
- **做法**：`delete_blocker(kind, doc, user)` 统一把关：已接入仿真的本体（`auto.in_code`）和代码里已实现的任务（`auto.module`）回 409；评测只有管理员或提交人能删（403）；`episode` / `prototype` 页面没有删除入口，只允许管理员（403）。前端 `onFieldChange` 在保存失败时把值放回去并重绘（若期间已有更新的编辑则不动那个字段）；`removeDoc`、`unregisterTask` 失败弹 toast，不再关抽屉。
- **验证**：`test_server.py` 新增本体 409、评测成员 403、episode 成员 403，全部通过；没有端到端点击验证回滚。
- **部署**（18:41）：`5090-2:/root/RoboDojo` 从 `a6bb5b5` 快进到 `c5bfc22` 并重启服务（端口 8765，未登录 DELETE 回 401，新页面脚本已生效）。部署机上另一会话未提交的 `HANDOFF.md`、`README.md`、`ASSETS.md`、平台 `index.html` / `server.py`（各一行的 `generation_command`、`Garment/Articulation` 改动）已三方合并回去，无冲突，仍是未提交状态；合并前的备份在 `.cache/deploy-overlap-<时间>/`，全部未提交改动的 patch 在 `.cache/deploy-dirty-<时间>.patch`。拉取时用了 `GIT_LFS_SKIP_SMUDGE=1`（LFS 下载超时），所以这次新增的 Aurora 机器人 STL / STEP / zip 在部署机上是 LFS 指针；要在那台机器上跑 Aurora 需先 `git lfs pull`。
- **未做**（审查里的其余项）：深链接（刷新丢抽屉）、抽屉焦点陷阱、照片上传/删除触发整库重扫、批量质检逐个请求、驳回不强制选问题标签、删除改软删除（回收目录）、登录锁定可被恶意触发。

### 数采平台：管理员删除场景（2026-10-22，直接推 `main`）

- **用户要求**：场景重建里加删除，只有管理员能删。
- **做法**：`DELETE /api/items?kind=scene` 非管理员回 403；未建模的场景整目录删除（`registration.json`、照片、预览一起删，原来只删 `registration.json`，照片目录留着，下次扫描又冒出来）；已建模的场景（有 `*.usd` / `usd/`，或在 `build_asset.SCENES` 里）回 409，提示在仓库里删。场景抽屉的「删除场景」按钮只对管理员、且对未建模场景显示（已登记未建模和只有照片的都有）；原来人人可见的「删除登记」去掉了。
- **验证**：`test_server.py` 新增成员 403、已建模 409、整目录删除三条；本机 `check.sh`（ruff 0.11.7 经 `uvx`）35 passed；页面脚本 `node --check`。
- **部署**（13:22）：`5090-2:/root/RoboDojo` 从 `4f8cccf` 快进到 `fafb475` 并重启服务。部署机上有另一会话（杨开元）未提交的「研究资产 / prototype」平台改动、学校场景改动和 HANDOFF、ASSETS 笔记：平台两文件三方合并无冲突；`HANDOFF.md` 两边段落都留，`ASSETS.md` 实验室、深圳行取主线、学校行取部署机版本；仍是未提交状态，等那边入库。合并前的四个文件备份在 `.cache/deploy-overlap-20261022-132146/`，全部未提交改动的 patch 在 `.cache/deploy-dirty-20261022-132106.patch`。没用 `git stash`：部署机跳过 LFS smudge，stash 回来会把 `real_scene4.usd` 写成指针。新提交里 7 张实验室贴图（LFS）从本机 rsync 了实体。部署机上用系统 python 跑 `test_server.py` 6 项通过，研究资产 7 项仍在。
- **注意**：部署机上删除的是工作区文件；已入库的场景（如 `real_scene5_shenzhen_lab` 的登记和照片）被删后部署机检出会变脏，需要入库同步。

### 深圳实验室倒豆 500 条（2026-10-22，`chongzheng/datagen-shenzhen-beans` 快进进 `main`，已上传 ModelScope）

- **用户要求**：深圳实验室场景；高量杯倒进矮量杯或白色塑料马克杯；2–5 个无关干扰物；500 条；多卡并行。看过首批视频后改为：红豆 300–600（原 100–300）、抓取要稳、两杯不能碰。
- **数据集** `g1d_shenzhen_pour_beans_cup_or_mug_500`：500 回合、199697 帧、30 Hz，XPolicyLab 官方转换器出的 LeRobot v3.0；目标矮量杯 257、马克杯 243；豆数 320–594；干扰物 2/3/4/5 个各 140/123/119/118 回合。私有仓库 `ChongZheng/g1d_shenzhen_pour_beans_cup_or_mug_500`。registry 已登记。
- **代码**：任务 `g1d_pour_beans_cup_or_mug`（指令按目标说 “…into the short measuring cup / the white mug.”）；插件 `scripts/datagen/plugins/g1d_pour_beans_cup_or_mug.py`，验收 `all_beans_retained_any_target_v2`：结尾 30 帧全部豆子在目标杯腔内、两杯 ≤ 15°；整回合两杯杯身不接触（圆柱采样 + 马克杯把手）、目标杯 ≤ 15°、干扰物位移 ≤ 2 cm，违规即结束回合；`scripts/objects/plastic_mug_shape.py`（马克杯尺寸、原点偏移、杯腔）；`scripted_demo.cup_to_cup_actions` 按杯种取夹持高度、下倾角、杯腔，源杯先在原地升到倒豆高度再横移（旧版 43% 回合在搬运时擦碰）；布局 `scripts/g1d/prepare_bean_pour_layouts.py`（复用办公室采样器；马克杯把手朝持杯手指方向 ±40°；豆数目标 350–630，因颗粒网格采样实际 320–594；干扰物从 19 类 Clutter 直立放在桌后部和两侧，离杯 ≥ 0.16 m）；env 配置 `g1d_shenzhen_lab_beans_collect`；`run_batch.py --per-gpu N`，以及进程位多于分片时空队列 pop 崩溃的修复。
- **运行** `5090-2:/data/robodojo-runs/shenzhen-beans-20261021`，`output/datagen/shenzhen-beans-v2`，代码 `1d39c9d`（rebase 前的提交号，内容同 `main` 上的对应提交）。GPU 0/6/7 每卡 3 进程，6.3 小时，751 回合 505 合格（67%；矮量杯 262/372、马克杯 243/379；左手 246/364、右手 259/387）。不合格：结尾条件 143、目标杯倾斜 87、两杯接触 15、干扰物被碰 1。100–300 豆的 v1 批次（199 回合 156 合格）已弃用。
- **验证**：导出读回 500/199697；`audit.py` 500/500 重算验收通过，布局互不相同（`final_validation.json`、`sha256.json`、`coverage.png`）；开环回放 seed500、seed509 各 4 条：手臂状态偏差 ≤ 2e-3 rad，6/8 复现合格，1 条豆子落点不同（190 颗留在源杯，颗粒物理开环发散），1 条稳定帧 29/30；上传后 `upload.py verify` 逐文件核对 sha256。本机 `check.sh`。
- **没做**：55 N 夹爪 A/B（另一会话 `c575c8e`）合格率同为 16/28，没合入；指令只有一种英文说法。

### 实验室场景 `real_scene3_lab` 的家具建成立体模型（2026-10-22）

- **用户要求**：实验室场景要把桌子、椅子、柜子也重建出来，而不是只贴图。原来只有操作台是几何体，房间里的家具都压平在四面墙的照片上。
- **做法**：相机沿用 `fit_photo.json`，在照片上手标落地点（桌脚、椅脚、柜底边），反投影到地面；p1、p4 都拍到的铁皮柜做三角化。尺寸取常见规格，再用照片核对。`build_scene.py` 新增 `FURNITURE`（15 件：北排 3 张工位桌 + 4 把网椅，西侧 2 张工位桌 + 2 把网椅，活动柜带纸箱，两门文件柜，木面边桌，圆咖啡桌）和六种参数化模型，放在 `background.usda` 的 `/Background/Furniture/`。这样 Room 入口、`render_scenes.py` 的取景（只对准 Background、Lights 以外的部分）和平台的「隐藏房间」都不用改。碰撞体都是盒体或 ≤ 50 点的凸包。墙面贴图把家具的投影区域膨胀 21 px 后抠掉，按行中值补色；操作台那块原来用 Telea 修补，也改成按行补色。
- **照片之间的矛盾**（写进了 `PLAN.md`）：p2 的相机在画面边缘外推不准，按它算西墙转了约 13°，远处高度也偏低约 5 cm，所以西侧家具按与墙平行摆放。北排最右那张桌子按 p3 摆在 y≈3.05，p4 却要求 y≈2.45，相差 0.6 m；p4 左缘这一块用 `HAND_MASK` 手标多边形抠掉。圆桌只在 p4 出现，高度按 0.75 m 假设。
- **验证**：`check_scene.py` 24/24。新增 5 项：碰撞体 ≤ 64 点、家具落地、不进墙、离 G1-D 根节点 1 m 以上且离操作台 0.3 m 以上、家具之间不重叠；原来的站位等检查改成只看操作台。`preview.py` 的叠图用绿色画家具边线：p1、p3、p4 误差约 10 px，p2 约 20 px。本机 `check.sh` 29 passed 1 skipped；`export_glb.py` 输出 205 个网格、2.9 MB。`5090-2` 隔离目录 `/data/robodojo-runs/lab-furniture-20261022-003901/`（GPU 4）只载场景跑 `render_scenes.py`：退出码 0，没有报错，家具正常渲染、有投影。带机器人的脚本演示见下面「装共享库」。
- **平台**：部署机 `/root/RoboDojo` 只替换了这个场景 `preview/` 下的五个展示文件（`compare_photo.jpg`、`overview.jpg`、`robot_head.jpg`、`scene.glb`、`render/sim.jpg`，都不入库），旧文件备份在 `.cache/lab-preview-before-legs-20261022-112855/`。部署机的检出仍停在 `4f8cccf`，没有快进：上面有别的会话没提交的 `HANDOFF.md`、`airpods` 的 `spec.json`、`real2sim/scenes/real_scene4_school/` 的 9 个文件，以及未跟踪的 `real2sim/scenes/g1d_green_table/`，而且部署机这次连不上 GitHub。所以平台抽屉里这个场景的检查数、尺寸、拟合残差还是旧的，等下次快进再更新。浏览器缓存的旧图要刷新两次（`/file` 先显示缓存，再在后台校验）。
- **桌腿改直**（10-22 用户指出：中间桌子的腿是直的，不是斜的）：v1 在 p1 上标的四条立柱线其实落在 V 形底脚上，把立柱拟合成了外倾 15°。现在 `fit_photo.py` 只用一个 `col_x`（竖直），立柱线改在 p3 的两根立柱中线上取，结果 `col_x = 0.638`（桌端往里约 5 cm），相机变化 ≤ 3 cm，焦距 786.5 → 790.6 px。试过再加一个 Y 方向倾斜，拟合出来只有 1.5 cm，所以不加。p3 立柱线残差 4–15 px（暗处取点），其他照片的点残差不变。重新验证：`check_scene.py` 24/24；隔离目录重跑 `build_asset.py`，`g1d_lab` 的叠块、拾取 seed 0 都是 1.0（两个演示同时启动时，有一个读到同时生成的机器人 USD 半成品而报错，单独重跑就好了）；RTX 渲染重出。共享库的 `Room/real_scene3` 再次替换，旧版备份为 `/data/robodojo-assets/backups/backup-shared-20261022-112705.tgz`。
- **装共享库**（用户 10-22 同意：先验证再替换）：
  - 隔离目录 `5090-2:/data/robodojo-runs/lab-furniture-install-20261022-085858/`：资产复制自 `shenzhen-lab-20261021-125246`，缺的积木、小车和三类杂物另外补进来。在里面跑 `build_asset.py`（退出码 0），再用 `g1d_lab` 跑 `scripted_demo` 的 seed 0：拾取、叠块、量杯倒豆都是 `success_rate` 1.0、`eval_time` 1，五路相机画面正常。
  - 踩坑：起初拾取、叠块的 34 个 seed 全部判为不稳定。用旧房间、办公室场景对照，结果一样，说明和家具无关：复制来的资产里 `block`、`car` 只有元数据，没有 `object.usdz`。**5090-2 上的运行目录资产不全，跑别的任务前先确认 `object.usdz` 在。**
  - 只替换了共享库 `5090-2:/data/robodojo-assets/Assets` 的 `Room/real_scene3/`（`diff -r` 和验证产物一致），布局没动。旧版备份在 `/data/robodojo-assets/backups/backup-shared-20261022-101545.tgz`。
- **没做**：家具没有卷尺实测。（墙上的照片贴图和压平在上面的杂物 10-23 去掉了，见本节上方的 v3。）

### G1-D 夹爪力反馈（2026-10-21，分支 `chongzheng/robot-g1d-gripper-force`）

- **用户要求**：仿真里要能知道夹爪用了多大力，在三个方案里选了"指垫接触传感器"。
- **实现**：`robot_config/g1d.py` 新增 `FINGER_PADS`（四个手指关节各自对应的指垫 `*_dex1_finger_link_{1,2}_tip`，即 Link{1,2}_3），并打开 `activate_contact_sensors`。`RobotManager._get_SceneCfg` 发现 `FINGER_PADS` 时，给场景加 `robot{idx}_pads` 这个 ContactSensor。`get_gripper_force()` 返回每个指垫的接触合力大小（N，顺序同 `gripper_joints_name`），`ObsManager` 写进 `obs["gripper_force"][gripper_name]`。没写 `FINGER_PADS` 的机器人（X5、Franka）不受影响。录制器只取 `state_keys`，所以 16 维 state 和数据集格式不变（`CONTRACT.md` 已注明）。
- **验证**：本机 `scripts/check.sh` 通过（22 passed，1 skipped；契约单测加了 `gripper_force` 断言）。`5090-2` 隔离目录 `/data/robodojo-runs/gripper-force-20261021-142346`（GPU 2），`g1d_beans_collect` 量杯 seed 0：`success_rate` 1.0、`eval_time` 1；张开时力为 0，夹住时每个指垫 15–22 N（最大 22.6）。同一回合把上限改为 120 N、刚度改为 6e4（目录 `…-120n`，GPU 3，只改了服务器上的副本，没提交）：也成功，夹持中位约 24 N、最大 30 N。原因是脚本专家只把夹爪关到指令 0.3，力由刚度乘以剩余行程决定，到不了上限。`g1d_general_pickup` 没测：这份资产副本里没有它的布局。
- **改参数**（同日，用户按估算拍板）：每指刚度 3.6e4 N/m、上限 55 N。回归在 `5090-2:/data/robodojo-runs/gripper-force-55n-20261021-145151`（GPU 2–4），`g1d_beans_collect` 量杯 seed 0、100、101 全部成功（`success_rate` 1.0，`eval_time` 1）。夹持时开度 0.744–0.756，和旧参数一样；每个指垫的力中位 18–25 N，最大 31 N。脚本专家只把夹爪关到指令 0.3，所以力到不了 55 N 的上限。
- **合并 `main`**（PR #17 带来移动版 `g1d_mobile`）：`g1d_mobile.py` 也导出 `FINGER_PADS`，两版都有 `obs["gripper_force"]`；夹爪参数两版共用。合并后 5090-2 上桌面版量杯 seed 0 回归通过（`success_rate` 1.0，`eval_time` 1，夹持力中位 21 N）；移动版没在 GPU 上测（运行目录没有 `g1d_mobile_dex1.urdf`）。
- **没做**：力没有进数据集，也没给策略当输入；真机 Dex1-1 能否读出对应的量没查。

### G1-D 桌面版 / 移动版（2026-10-21，[PR #17](https://github.com/Zheng-Chong/RoboRSR/pull/17) 合并进 `main`）

- **用户要求**：仿真支持腰部、升降和底盘移动，分成桌面操作版和移动操作版；底盘和升降按官方方案。
- **官方方案**（unitree_sdk2 `example/g1/g1d`、`g1_agv_client.hpp`，宇树 G1D 开发者文档）：标准版推拉底盘无电驱，17 自由度（两臂 14、腰 2、升降 1）；旗舰版两轮差速，19 自由度。腰是底层 12 WaistYaw、14 WaistPitch 位置控制；升降是 `AgvClient.HeightAdjust` 速度指令（最大 76.5 mm/s，高度读 `rt/hispeed_state`）；底盘是 `AgvClient.Move(vx, 0, vyaw)`（±1.5 m/s、±0.6 rad/s，`vy` 忽略）。官方 `g1_d.urdf` 只有两个驱动轮、没有万向轮，也没有任何仿真配置（`unitree_sim_isaaclab` 不支持 G1-D）。官方 URDF 里腰部关节名就和转轴对不上（`torso_Joint` 绕 z 是偏航，`Yaw_Joint` 绕 y 是俯仰），不是 v4 改的，CONTRACT 已更正。
- **决策**（用户选定桌面版身体自由度为可选键）：
  - 动作键：`waist_joint_state` [偏航, 俯仰] rad，`lift_joint_state` [高度] m（0–0.42，两级各一半），`base_velocity` [vx, vyaw]（仅移动版）。可选，缺省保持（底盘缺省为 0），旧 16 维策略不用改。
  - 移动版底盘用虚拟平面关节（`base_x/y/yaw_joint`，在起点坐标系里），按差速运动学把 (vx, vyaw) 积分成位置目标并下发速度前馈；目标最多领先实测 1 cm / 0.02 rad，撞上东西会停而不是蓄力。轮子锁死、去掉碰撞体（两个轮子没有万向轮，靠轮子驱动会翻；轮子碰撞会拖地），底盘外壳（离地 3.4 cm）照常碰撞。
  - 升降和腰按官方限速（0.0765 m/s 分到两级、5 rad/s）；复位时直接把身体关节写回默认值（升降柱 1 s 内开不回来）。
  - 观测要 env 配置 `observation.robot.body_states: true` 才加（只有 `g1d_mobile` 打开），所以桌面版六个配置的观测和以前完全一样。
- **改动**：`env/robot_manager/robot_class/g1d.py`（身体键 ↔ 关节的映射）、`robot_manager.py`（关节索引、复位、初始保持值、控制下发、`get_body_state`，注册 `g1d_mobile`）、`robot_config/g1d.py`（`mobile` 参数；执行器拆成 lift、waist、base）、`robot_config/g1d_mobile.py`、`x5.py`（`asset_name`，移动版读 `Assets/Robots/g1d/`）、`obs_manager.py`、`eval_env.py`（校验、身体键转控制、腰和升降在动作内插值）、`build_asset.py`（多写 `g1d_mobile_dex1.urdf`，`SCENES` 加 `g1d_mobile` 生成办公室布局）、`env_cfg/g1d_mobile.yml`、`env_cfg/robot/g1d_mobile.yml`、`_robot_info.json`、新测试 `scripts/g1d/test_g1d_body.py`（进 `check.sh`）、GPU 自检 `scripts/g1d/body_probe.py`；README、CONTRACT 同步。`test_server.py` 的期望改为办公室场景对应 `g1d` 和 `g1d_mobile` 两个配置。
- **验证**：
  - 本机：ruff 0.11.7（改动文件）、`git diff --check`、pytest 26 passed 1 skipped（XPolicyLab 空）、任务清单检查。
  - `5090-2` 隔离目录 `/data/robodojo-runs/g1d-mobile-20261021/`（资产从 `school-scene-20261020-114517` 复制，`g1d_mobile_dex1.urdf` 由 `mobile_urdf()` 从其中的 `g1d_dex1.urdf` 生成，`Eval_Layout/RoboDojo/g1d_mobile` 软链接到 `g1d`；没跑 `build_asset.py`，那边没有 `unitree_ros`）。用量杯任务 seed 100（运行目录只有量杯布局）：
    - `body_probe.py --env_cfg_type g1d_mobile`，2 回合都通过：升降 +0.1 m、腰 [0.3, 0.2]、后退 2 s 到 -0.6 m、原地转 2 s 到 0.6 rad，误差都 < 1e-5；躯干世界位姿跟着底盘走；不发底盘键 0.5 s 后速度 4e-5 m/s；第二回合开始时底盘和升降回到默认；`_result.json` success_rate 1.0、eval_time 2。截图在本机 `output/g1d_body_probe_20261021/`。
    - `body_probe.py --env_cfg_type g1d`，2 回合都通过，桌面版拒绝 `base_velocity`。
    - 回归：`scripted_demo.py --env_cfg_type g1d --task_name g1d_pour_beans_measuring_cups --seed 0` success_rate 1.0、eval_time 1。
  - 踩坑：运行目录的资产只有量杯布局，拾取任务 seed 0 没有布局时 `main.py` 不报错直接退出；Kit 退出时会吞掉缓冲的 stdout，要 `PYTHONUNBUFFERED=1` 才看得到 `[main]` 输出。

### 深圳实验室场景 `real_scene5_shenzhen_lab`（2026-10-21，[PR #22](https://github.com/Zheng-Chong/RoboRSR/pull/22) 合并进 `main`，已部署）

- **输入**：平台登记 `registration.json`（卷尺：桌面 0.75 m 高、1.20 × 0.60 m、厚 2 cm；储物柜 75 × 120 × 45 cm；后沿贴墙；顶条面光源）和 6 张照片，从 `5090-2:/root/RoboDojo/real2sim/scenes/real_scene5_shenzhen_lab/` 同步，入库。
- **建模**（从 `real_scene3_lab` 的写法复制）：`fit_photo.py` 在 5 张照片上手标桌沿、立柱、桌脚、柜角（4915 和 4914 同机位，不用），桌面尺寸、厚度、柜子尺寸、贴墙都固定成登记值，只拟合相机、共享焦距、桌腿和柜子位置。桌沿残差 ≤ 3.7 px；焦距 773.6 px，与 EXIF 26 mm 等效的 769 px 一致。`build_scene.py` 出 `usd/`（背景、桌子、柜子、灯光四层）和 `real_scene5.usd`；碰撞体全是盒体。`check_scene.py` 22/22。`acceptance.py`：桌高、长、宽误差 0。
- **和登记不一致**（按照片建，写进了 `PLAN.md` 和 `scene_spec.json`）：“四条腿”实为两条 T 形升降腿；“条纹瓷砖”实为方块地毯；桌上有 ChArUco 板但没量格子，没用。
- **站位未实测**：`env_cfg/robot/g1d_shenzhen_lab.yml` 根节点 y=-0.73（桌沿在前 0.13 m），桌子中线；`SCENES` Room 位置 (0, -0.30, 0)，物体不平移；升降柱各 0.035（桌高比办公室高 0.07 m）。
- **灯光**：4 条 1.2 × 0.15 m RectLight，6000 K，强度 54000；`lighting.status: recorded`。在 Isaac 里把 `cam_third` 放到 4916 的拟合位姿对了三轮颜色（数值表在 `PLAN.md`），最终墙 / 桌 / 地毯和照片差 12 / 10 / 1 sRGB 级。
- **顺手修的 bug**：`build_asset.py` 的 `seat_wrist_camera` 在临时目录里建 meshes 软链接时用了 `out` 的原样路径，`--assets` 传相对路径时链接断开，报 `Missing mesh: .../AGV_link.STL`；改为 `.resolve()`。默认参数（绝对路径）不受影响。
- **验证**：
  - 本机：`scripts/check.sh` 通过（22 passed，1 skipped）；新场景脚本单独跑过 ruff 0.11.7；`test_scenes.py` 加了 `g1d_shenzhen_lab` 的期望站位。
  - `5090-2` 隔离目录 `/data/robodojo-runs/shenzhen-lab-20261021-125246`（GPU 3）：资产 = 学校场景运行目录的 `Assets` + 平台镜像的 `arx_x5` 布局和物体元数据；`unitree_ros` 里唯一需要的 URDF 在本机下载后放进 `.cache/unitree_ros`（5090-2 上不了 GitHub）。`build_asset.py --assets Assets` 退出 0，`g1d_shenzhen_lab` 739 个布局。`scripted_demo --env_cfg_type g1d_shenzhen_lab --task_name g1d_pour_beans_measuring_cups --seed 0`：success_rate 1.0、eval_time 1，四路相机正常；`cam_third` 换到 4916 / 4913 位姿又各跑一次（也都 1.0），运行目录的相机配置已还原。
  - 对比图在场景目录 `preview/`（不入库）：`compare_photo.jpg`（几何叠线）、`compare_isaac.jpg`（照片 vs Isaac）、`robot_cameras_isaac.jpg`（四路相机）；已拷到 `5090-2:/root/RoboDojo/real2sim/scenes/real_scene5_shenzhen_lab/preview/` 给平台显示。
- **共享库**（用户同意后，2026-10-21 13:5x）：`Room/real_scene5`（8 个文件）和 `Eval_Layout/RoboDojo/g1d_shenzhen_lab`（574 个布局，0/1/2 三组）装进的是迁移前的旧资产库，**`5090-2:/data/robodojo-assets/Assets` 里没有**，要从上面隔离目录的验证产物补装（见「剩余事项」）。
  - **去掉了 `g1d_pour_beans_measuring_cups_*`（165 个）**：共享库没有 `measuring_cup`，其他配置也没有这个任务的布局。
  - 生成输入核对：同一次运行生成的 `g1d_lab` 和共享库的 `g1d_lab` 比，拾取、叠块逐字节相同；倒水、杯对杯只有豆子参数不同，因为**共享库里 `g1d`、`g1d_counter`、`g1d_lab` 的这两个任务布局还是旧的 4 mm 豆子参数**，当前代码是 5.6 mm。`g1d_shenzhen_lab` 按当前代码生成，所以和旧配置在这两个任务上不一致（见「剩余事项」）。
  - 平台：`5090-2` 的元数据镜像补了同样的 574 个布局 json（整体重刷镜像时会从共享库带上）。
- **部署**（14:00）：`5090-2` 从 `d5db8aa` 快进到 `2975b4a`（推临时分支再 `--ff-only`）；部署机 `HANDOFF.md` 里另一会话的绿幕桌记录照旧先存为 `.cache/handoff-local-20261021-135957.patch`，快进后重新应用；airpods `spec.json` 的平台时间戳改动保留。`real_scene5.usd` 和地毯贴图检出后只是 LFS 指针，从本机 rsync 真实文件后 `git add` 刷新 stat。重启服务后未登录 `/api/info` 401；部署机上直接调用 `scan_scenes()`：已建模、配置 `g1d_shenzhen_lab`、离线检查 22/22、拟合 5 视角（最大 8.1 px）、5 张渲染图。网页里点「同步项目数据」即可看到。
- **没做**：站位卷尺和叠图（要真机头部、腕部画面和关节角）；灯光没和头部相机比。

### 数采平台任务登记（2026-10-20，[PR #11](https://github.com/Zheng-Chong/RoboRSR/pull/11) 合并进 `main`，已部署）

- **用户要求**：任务采集也加新建 / 登记按钮，主要能选泛化等级，并选定所用物体范围、干扰物、可用场景，以及其他泛化。
- **页面**：「任务采集」新增「登记任务」四步向导，沿用场景和物体登记的向导组件：
  1. 任务定义：新建（ID `g1d_<后缀>`，不能和已有任务重名），或给已有 G1-D 任务登记泛化方案（物体角色从任务配置的 label 预填）；中英文名、语言指令（英文，原样发给策略）、成功判据（必填，用于写 `run_reward`）、用手、预计时长、合格回合目标、负责人；
  2. 物体角色：每个角色一个 label、每回合数量、候选物体（从物体资产里选，可多选）、可选 x/y 范围和朝向随机；干扰物：数量范围、指定物体、是否也从 Clutter 库取；
  3. 场景：每个场景设为训练、L4 保留或不用，未建模的场景也能选；至少一个训练场景；
  4. 泛化等级 L0–L4：勾选等级，范围和目标布局数从原 `LEVELS` 预填，可改；L3 选保留实例；选了 L4 必须有保留场景；其他泛化（预设：桌高、站位、初始姿态、指令改写、控制延迟）；脚本专家思路、其他要求、备注。
- **落盘**：服务端 `write_task_registration` 写 `real2sim/tasks/<任务>/registration.json`，场景附上加载它的 env 配置（取自 `build_asset.SCENES`），空字段省略（`compact` 现在也递归处理列表）。`scan_tasks` 把只有登记、还没实现的任务也列出来（`runnable: False`、`module: None`），流程里「任务配置」显示为待办，而不是不通过。
- **抽屉**：登记过的任务顶部是给 coding agent 的实现任务（新任务指向 CLAUDE.md 的任务约定和 `scripts/datagen/SKILL.md`，已有任务只补布局和采集设置），下面是登记方案摘要和可直接编辑的文字字段；分级评测集表格改为只列登记的等级，显示登记的范围和目标数。「删除登记」：未实现的任务删记录，已实现的只清掉登记，保留负责人、目标和采集记录。
- **验证**：`test_server.py`（登记 JSON、场景映射 env 配置、列表内空字段省略、未实现任务出现在扫描里、坏 id 400、删除）；`check.sh` 的 ruff、diff、任务清单；pytest 22 passed、1 skipped。浏览器里走完向导：缺指令、角色没有 label、角色没选物体、干扰物最少大于最多、没有训练场景、选了 L4 却没有保留场景都被拦住；提交后文件内容正确，列表显示「待实现」，抽屉文字字段写回文件，「已有任务」模式预填了量杯任务的 3 个角色。测试中发现最后一步的校验没在提交前跑，已修复。测试数据已删。
- **部署**：`5090-2` 从 `4e9567b` 快进到 `73b2c89`，部署机 `HANDOFF.md` 的另一会话记录照旧先存补丁、快进后重新应用；重启后本机和公网未登录 `/api/info` 401，页面带「登记任务」。线上登记的 `real2sim/tasks/*/registration.json` 要拷回入库。

### 数采平台场景登记（2026-10-20，[PR #10](https://github.com/Zheng-Chong/RoboRSR/pull/10) 合并进 `main`，已部署）

- **用户要求**：场景重建也按物体资产那样登记，每个场景不少于 5 张不同角度的照片，再加需要人工提供的信息（字段由 agent 设计）。
- **页面**：「场景重建」新增「登记场景」三步向导，和物体向导共用步骤条、校验和拖放组件（抽成 `wzFld`/`wzPane`/`wzNav`/`wzFoot`/`photoDrop`，`wizGo` 按当前打开的向导取步骤和校验函数）。
  1. 中英文名称，目录名 `real_scene<N>_<后缀>`（N 取已有最大号 + 1，后缀由英文名生成，可改，不能和已有场景重名），类型、地点、用途（孪生 / 训练泛化 / L4 保留），照片至少 5 张，不够不能下一步；
  2. 卷尺：桌面离地高、长、宽必填（cm），可选厚度、测量日期、支撑形式、桌面外观、桌沿形状；机器人站位（桌沿到根节点、横向偏移、偏角、升降柱读数）；ChArUco 标定板（勾上后格子实测边长必填，加板角到桌左沿、前沿的距离）；
  3. 地面、墙面、后沿到墙距离、要建模的固定物；光源、色温、照度、自然光；是否已拍机器人相机画面；计划任务（G1-D 自建任务多选）、建模要求、备注。
- **落盘**：服务端 `write_registration` 写 `real2sim/scenes/<场景>/registration.json`。卷尺值换成米，按 `scene_spec.json` 的 `measurements` 键和格式写（`table_top_z` 等，`tool: 卷尺`、`date`），空字段省略（0 保留）。照片上传 `/api/photo?kind=scene` 进 `reference/`，删除照片放行 `real2sim/scenes/`。场景 id 校验 `real_scene\d+_[a-z0-9_]+`。不新建 `scene_spec.json`：`acceptance.py` 要求场景已接入 `build_asset.py`，未建模的场景放进去会报错。
- **部署**（23:2x）：`5090-2` 从 `daf4ea0` 快进到 `4e9567b`（推临时分支再 `--ff-only`）。快进前删掉了和 `main` 内容一致的未跟踪 airpods 文件（`spec.json` 和 3 张照片，LFS oid 核对过），检出后照片只剩 LFS 指针，又从本机 rsync 回真实图片；部署机 `HANDOFF.md` 里另一会话（绿幕桌相机标定）未提交的一段先存为 `.cache/handoff-local-*.patch`，快进后重新应用。重启服务后扫描到 5 个场景（含未入库的 `g1d_green_table/`），本机和公网未登录 `/api/info` 都是 401，页面带「登记场景」。
- **显示**：「照片」阶段改为至少 5 张才算通过，旧场景里吧台（2 张）、实验室（4 张）、学校（2 张渲染）因此变成待办。「尺寸实测」阶段没有手填桌高时，用登记的桌高。已登记但还没建模的场景，抽屉顶部是给 coding agent 的建模任务文本（指向 `real2sim/scenes/SKILL.md`），下面是照片上传/删除、验收进度和可编辑的登记信息；建好后登记信息仍在抽屉里。`real2sim/scenes/SKILL.md` 加了「平台登记」一节。
- **验证**：`test_server.py`（新增：登记写出的 JSON 全量比对、坏 id 返回 400、场景照片上传/删除、扫描识别已登记、删除登记会删文件）；`check.sh` 里的 ruff 0.11.7、`git diff --check`、任务清单；pytest 22 passed、1 skipped（本机没有 pytest，用 `uv run --with pytest ...` 补）。本机起服务在浏览器里走完向导：3 张照片被拦、6 张通过、缺桌高被拦、勾标定板不填格子被拦；提交后 `registration.json` 和 6 张照片落盘，抽屉显示建模任务；抽屉里改墙面会写回文件。测试场景目录已删。没有在手机宽度下截图检查。

### 耳机充电盒 `airpods/00000` 实物孪生（2026-10-20，PR #7 合并进 `main`）

- **输入**：平台登记 `real2sim/objects/Rigid/airpods/00000/`（`spec.json` + 3 张照片，从 `5090-2:/root/RoboDojo` 同步）：PP 塑料、白色、38 g，`尺寸（高 × 宽 × 厚）：46.40 × 54.40 × 21.38 毫米`。
- **脚本** `scripts/objects/make_airpods.py`：平放的圆角盒，沿"高"放样，截面是"宽-厚"平面里的圆角矩形；俯视圆角 R15、边缘圆角 R8、盖深 16 mm 是照片估计。可见部件：壳 `model`、盖缝 `seam`（壳上 0.3 mm 深的槽加槽底灰带，不超出外形）、USB-C 口 `port`。碰撞体是一个 64 顶点凸包，比外观最多小 1.2 mm。不写摩擦（用默认）。`measurements_mm` 写 `高`/`宽`/`厚`，从壳的网格量。
- **踩坑**：第一版凸包是贪心选点，落地后歪 2.4°、下沉 0.7 mm（GPU 和 CPU 物理都一样，延长到 6 s 也一样，改成 60 顶点也一样）。原因是 PhysX 烹饪的平面容差 0.7 mm：离平底面不到 0.7 mm 的点被合并，底面就不平了。现在凸包的点要么正好在平面上，要么离开 ≥ 1.5 mm；已记进 SKILL「常见坑」。
- **验证**：
  - 本机：`scripts/check.sh` 通过（用 `uv run --with ruff==0.11.7 ...` 补依赖；22 passed，1 skipped）；pxr 打桩跑几何和 `self_check`。
  - `5090-2` 隔离目录 `/data/robodojo-runs/airpods-20261020-194222`（GPU 3）：生成到 `ovl/Rigid`，`check_object.py` OK：z=0.0107（期望 0.0107）、倾角 0.00°、速度 0。尺寸：高 46.4 / 宽 54.4 / 厚 21.4 mm，对实测误差 0 / 0 / 0.02 mm；质量 0.038 kg。
  - 渲染图 `preview/sim.png` 和 3 张实拍对比过：轮廓比例、盖缝位置、USB-C 口一致，仿真高光比实拍弱。已放到本机和部署机的同一路径。生成产物也拷到了本机 worktree 的 `Assets/`（不入库）。
- **共享库**（用户同意后，20:22）：新目录 `Object/RoboDojo/Rigid/airpods/00000`，没有覆盖任何东西，所以没做备份；从隔离目录 `ovl/Rigid/airpods/00000` 经本机中转拷入，三个文件的 sha256 和验证产物一致。
- **平台**：没有整体重刷镜像（会删掉手动放的纸杯纸盘元数据），只把这个 id 的 `metadata.json`、`description.json` 拷进镜像（和共享库一致，以后整体重刷也会保留），再重启服务重新扫描。数据库里显示：已入库、质量 0.038、`measurements` 高 46.4 / 宽 54.4 / 厚 21.4、有渲染图；「生成脚本」为空，因为部署机代码还没更新到含 `make_airpods.py` 的 `main`。
- **尺寸文本**：登记原文「尺寸（高 × 宽 × 厚）：46.40 × 54.40 × 21.38 毫米」旧版 `parseDims` 拆成乱码；PR #9 的新解析拆出 `高`/`宽`/`厚`（本机用 node 跑过），和 `measurements_mm` 对得上，登记不用改。

### 学校实验室场景和纸杯纸盘接入（2026-10-20，PR #2，已合并进 `main`）

- **来源**：同事在 sys01 上做的 MuJoCo 孪生 `g1d_food_sorting`，10-20 整包拷到了 `5090-2:/root/g1d_sim_assets_20261020`（`SHA256SUMS` 通过）。用户选的范围：场景，加上杯盘（用包里的拟合几何）；花材（40 簇）不接。
- **场景** `real2sim/scenes/real_scene4_school/`（Room `real_scene4`，env 配置 `g1d_school`）：
  - `build_scene.py` 读 `bundle/environment_manifest.json` 里的桌面四角（初始躯干坐标系），按 `reference.npz` 里记录的躯干偏航（12 号电机 0.067 rad）换到底盘坐标系，拟合成矩形：1.065 × 0.596 m，离地 0.763 m，四角残差 15 mm。绿幕取自源场景的 `backdrop`。桌腿、房间、灯光没观测到，是随手定的。只需要 pxr 和 numpy：`uv run --no-project --with usd-core --with numpy python real2sim/scenes/real_scene4_school/build_scene.py`。
  - 站位：桌沿在根节点前 0.19 m，桌面中心在机器人右侧 0.083 m，底盘左偏 1.63°（`env_cfg/robot/g1d_school.yml` 根节点 y=-0.79）。`build_asset.py` 里 `SCENES` 新增一行：Room 位置 (0.0828, -0.302)，物体平移 (0, -0.06)。
  - **和前三个场景不同**：升降柱保持 0，桌面相对躯干的高差按拟合值保留（0.082 m），不统一成办公室的 0.165 m。偏航来自"12 号电机就是 `torso_Joint`、方向与 URDF 相同"这个假设，没在真机上核对。细节见该目录的 `PLAN.md`。
- **物体** `scripts/objects/make_school_tableware.py`：复用 `make_plastic_cups.py` 的放样、杯壁分片碰撞体和 `save()`。
  - 纸杯：读 `bundle/cup_shapes.json` 的拟合轮廓（每只是两只纸杯套在一起）。
  - 纸盘：平底加锥形边，尺寸取自孪生的网格。
  - 质量取自孪生的密度假设，颜色是孪生的 sRGB 纯色换算成线性值（第一次没换算，黑杯渲染成灰色）。
- **验证**：
  - 本机：`scripts/check.sh` 通过（22 passed，1 skipped：worktree 里 XPolicyLab 是空的）；`test_scenes.py` 的期望值加上了 `g1d_school`。新文件已手动跑过 ruff（check.sh 只看已跟踪的文件）。
  - `5090-2` 隔离目录 `/data/robodojo-runs/school-scene-20261020-114517`：
    - `Assets/` 复制自 `office-beans-random-20261019` 的覆盖目录，再手动装上 `Room/real_scene4`。
    - `g1d_school` 的布局由运行目录里的 `school_layouts.py` 从该目录的 `g1d` 布局换算得到：Room 换掉，物体抬高 0.0828 m、平移 -0.06 m。**没有跑 `build_asset.py`**，因为 5090-2 没有 `g1d_v4`、`unitree_ros` 和完整资产库。
    - `check_object.py`：5 件物体全部 OK（倾角 0°，落地高度和半高相差 ≤ 0.1 mm）。
    - `scripted_demo.py --env_cfg_type g1d_school --task_name g1d_pour_beans_measuring_cups --seed 0`：成功，`_result.json` 的 success_rate 1.0、eval_time 1。头部画面和源孪生的渲染一致（深绿幕、木色桌板）。注意这个配置的步长是 1/300 s，颗粒任务正式评估仍然要用 `g1d_beans_collect`。
- **没做**：卷尺、叠图（真机画面在 sys01 上，这次 SSH 连不上）、灯光；杯盘没有任务和布局；没有装共享库。

### 采集、评估流水线规范化（2026-10-19，PR #1，2026-10-20 合并进 `main`）

- **起因**：用户要把"基于 Coding Agent 的 Real2Sim 采集 + 数据生成 + 仿真评估"做规范。在建议清单里，用户选了四项：数据契约、通用采集流水线、Agent 文档和 CI、场景标准化。
- **数据契约**（`scripts/datagen/CONTRACT.md`）：
  - 发现的问题：评估时给策略的夹爪 state 是上一步的指令值（`prev_control`），而旧数据集里存的是实测开度。
  - 对策：新增 env 配置项 `observation.robot.ee_state: measured`（`env/observation_manager/obs_manager.py`），G1-D 的四个配置都打开；不写这个键时行为不变，X5 等任务不受影响。
  - 录制直接写 XPolicyLab 标准轨迹 HDF5：state 取评估时的 obs，指令取评估时给策略的那句。LeRobot 只通过官方转换器生成。
  - 物理配置写进每个回合的 `additional_info/env_cfg` 和质检单。颗粒任务不要在 1/300 s 下评估。
  - 回放证据：
    - 两条录制回合在 `g1d_beans_collect` 下重放：state 偏差 ≤ 1e-4 rad；一条严格验收通过，另一条差 1 颗豆子；
    - 同样的动作放到 `g1d`（1/300 s）下：各洒出 57–59 颗，约 9%，连任务自身的判据都不通过。
- **评估入口**：
  - `src/eval_client/main.py` 新增三个参数：`--policy_module`（在进程内跑策略，不起服务器）、`--layout_ids`、`--allow_train_layouts`。
  - `env/seed_manager/seed_manager.py`：seed 目录里有 `split.json` 且标为 train 时，评估直接拒绝运行。
  - `EvalEnv` 新增 `end_on_success`（默认 True，任务判据达标即结束回合）和 `task_success`（任务判据是否触发过），取代采集时 monkey patch `get_reward` 的做法。
  - `scripted_demo.main()` 改用 `--policy_module`，不再往 `sys.modules` 里塞假的策略包。`cup_to_cup_actions` 新增参数 `pour_share`（不能叫 `pour`，会和函数内部的 `pour()` 重名；第一次 GPU 运行就是因此报的 TypeError）。旧采集器通过改模块常量 `C2C_POUR` 的方式仍然有效。
- **通用流水线** `scripts/datagen/`：
  - `collect.py`：录制器和 worker；
  - `run_batch.py`：分片（写 `split.json`）、多卡调度、续跑，记录源码和资产的 sha256；
  - `export.py`：调用官方转换器，再用 LeRobot 加载器逐回合核对长度、指令和首尾帧，生成数据集卡片；
  - `audit.py`：从原始数据独立复算验收，统计布局覆盖，写 `final_validation.json` 和 `sha256.json`；
  - `replay.py`：开环回放，检查数据环境和评估环境是否一致；
  - `upload.py`：上传 ModelScope；
  - `plugins/g1d_pour_beans_measuring_cups.py`：量杯任务插件，复用 `collect_office_beans` 里的计数和判据，验收版本 `all_beans_retained_v2`；
  - `registry.json`：已有的两批数据；
  - `SKILL.md`：操作手册，采集相关的常见坑已从本文件移到这里。
- **场景**：
  - `scripts/scenes/charuco.py`：打印标定板、检测、相机标定、求位姿；
  - `scripts/scenes/overlay.py`：用 URDF 正运动学加相机配置得到头部或腕部相机的位姿，把桌角和桌沿投影出来，和真实画面上的标注比较像素误差；
  - `scripts/scenes/acceptance.py`：按月度目标汇总三个场景的 `scene_spec.json`；
  - `real2sim/scenes/SKILL.md`：现场拍摄、卷尺测量和灯光记录规范。
- **Agent 文档和 CI**：
  - `CLAUDE.md` 新增本项目流水线的导航和规则（一个会话一个 worktree、提交前跑检查）；
  - 本文件瘦身；
  - README 加了数据生成入口、仓库结构和协作规则；
  - `scripts/check.sh` 和 `.github/workflows/checks.yml`：只对改动过的文件跑 ruff（旧文件还没格式化过），再跑单测和任务清单检查。为了让检查通过，顺手修了 `eval_env.py` 的一处 UP038 和 `main.py` 的一处格式问题。
- **验证**：
  - **本机**：`bash scripts/check.sh` 通过，共 23 个单测（采集 7、场景 5、量杯 6、平台 5）、ruff 0.11.7、任务清单检查和 `git diff --check`。
  - **CPU 单测上服务器**：在 `5090-2` 的仿真环境里跑了 17 个单测，用的是 OpenCV 4.11，包括 ChArUco 检测和"XPolicyLab 读取器读回我们写的 HDF5"。
  - **GPU 验证**：在隔离目录 `datagen-20261019-225252` 里跑（资产是 100 条那一轮的同一份，共享库没动）：
    - 脚本专家走新的 `--policy_module` 入口，`g1d` 下量杯 seed 0：`success_rate` 1.0，`eval_time` 1；
    - `run_batch.py` 用 2 张卡、分片 300 和 301 各 2 个布局：4 次尝试 4 次合格，每条 672 颗豆子全部进矮杯；夹持时夹爪 state（实测）是 0.75，action（指令）是 0；
    - 在 seed 300 上不加 `--allow_train_layouts` 跑评估，被拒绝；
    - 开环回放见上面"数据契约"一节和 CONTRACT（采集配置下偏差 ≤ 1e-4 rad，1/300 s 下洒出约 9%）。
  - **导出和审计**：在 `5090-2` 的隔离目录 `datagen-pipeline-20261019-223558` 里跑：官方转换器转了 2/2 个文件，每臂 8 维，AV1；`export.py` 逐回合核对通过（810 帧）；`audit.py` 输出 validated。
  - 原始数据已删除。本机留档在 `output/datagen_validation_20261019/`（报告、日志、质检单、数据集元数据、两帧图像）。
  - **合并 `a1b6db5` 之后复跑**：
    - 脚本专家跑量杯 seed 0：`success_rate` 1.0；
    - 采集探针（候选布局 7）：录制正常，但这一回合撒了 1 颗（671/672），没通过严格验收。同一个布局在 100 条那一轮里 392 帧就合格了；`a1b6db5` 改了倒豆循环的计数，会把杯角的豆子也倒完，这次倒了 452 帧。
  - **验证中发现并已修复**：`pour` 参数和函数内部的 `pour()` 重名；官方转换器在软链接目录下把根目录解析错了；只设 `CUDA_VISIBLE_DEVICES=1` 时渲染和计算不在同一张卡上，取相机数据失败（改成 `--device cuda:1 --device_id 1`）。
- **并行会话**：
  - 另一会话期间在 `main` 上的三个提交（`a1b6db5`、`353730a`、`4562fb4`，见下一节）都已合进来，每次都只有 `HANDOFF.md` 冲突，手工合并。
  - 物体建模 SKILL：`scripts/objects/SKILL.md`，以及 `CLAUDE.md`、`README.md`、平台 `index.html`、`export_office_beans.py` 的线程参数，仍在主工作区里，还没提交。

### 已完成：随机倒豆手 + 随机偏航 + 大范围位置的 100 条办公室数据（2026-10-19，`a1b6db5` 和 `353730a`，另一个会话）

- **用户要求**：左右手随机，两只杯子的偏航随机（用户说"很重要"），位置在能夹到的范围内尽量大；仍是办公室场景、100 条、严格全量判据、LeRobot 格式。
- **代码**：
  - `scripted_demo.flat_turn` 读取杯子的偏航，在 `C2C_FLAT_TURN` 窗口内转动手腕（相对原来的 45°，向外最多 35°、向内最多 15°），让指垫正好夹在一对平面上；超出窗口时取模 90° 的最近边界。56% 的朝向能正对，其余最多偏 20°。杯子在 45° 时转角为 0，旧行为不变。
  - `inside()` 对量杯改用 `measuring_cup_shape.in_cavity`。原来用的是杯口内切圆柱，角落里的豆子被算成已经倒出，于是只剩角落时杯子就回正，导致右手倒时有残留或撒豆。
  - `prepare_office_beans_layouts` 改为倒豆手一半对一半打乱，再加六维拉丁超立方采样：高杯 |x| 0.05–0.22 m，矮杯 |x| 0.05–0.18 m，y 从 −0.46 到 −0.28 m，偏航 0–90°。
- **探测**（运行目录 `5090-2:/data/robodojo-runs/office-beans-random-20261019` 的 `output/office_beans/exp{1,2,3}`，汇总脚本在本机 `.agent/remote-runs/office-beans-random/`）：
  - exp1（中心位置、极端偏航）：接杯手向内多转 25° 以上会把杯子碰倒，向外 44° 抓不起来；右手倒常剩下或撒出 1–5 颗。
  - exp2（修复后，全随机偏航）：18/24 合格，左手 11/12、右手 7/12，没有翻杯，也没有残留。
  - exp3（大范围，64 回合）：26/64 合格。失败主要是杯子离机器人太远（y > −0.29）或矮杯太靠外（|x| > 0.19）时掉杯，以及高杯太近（y < −0.46）够不到；落在选定范围内的是 16/23。
- **正式批次**：
  - 代码 `a1b6db5`，运行目录里关键文件的哈希和提交一致。
  - 400 个布局（左右手各 200），8 张卡，用旧采集器跑 collection_v3：176 个回合里 104 个合格（左 53、右 51），8 个进程退出码都是 0。
  - 协调脚本按手计数，左右各取最早的 50 条，硬链接到 `collection_v3/selected/` 后导出。
  - 数据集在 `5090-2:/data/robodojo-runs/office-beans-random-20261019/output/office_beans/collection_v3/lerobot`：517 MB，LeRobot v3.0，100 条，39827 帧，约 22.1 分钟。已登记进 `registry.json`（legacy 格式）。
- **验证**：
  - 导出器回读 100 条、39827 帧。
  - 原始审计逐条重算最后 30 帧：67200 颗全部转移，残留 0，散落 0；左右手各 50 条。
  - 覆盖：四个位置坐标按 20 档分箱全部覆盖，两只杯子的偏航（模 90°）18 档全部覆盖。
  - 最后 1 秒杯子的最大倾角 29.88°（阈值 30°）。
  - LeRobot 官方读取器解码了 600 张首尾帧，时间戳也通过。
- **ModelScope**（`4562fb4`）：经用户确认，上传为单独的私有数据集 `ChongZheng/g1d_office_pour_beans_random_hand_yaw_100`，和上一批分开。
  - 沿用服务器上的 `ms-venv` 和已保存的登录。服务器上的 `ms_upload.py`、`ms_verify.py` 改成由 `MS_DATA`、`MS_NAME`、`MS_MESSAGE` 三个环境变量指定目录和仓库，默认仍指向上一批；仓库里通用的上传脚本是 `scripts/datagen/upload.py`。
  - 核对结果：远端 17 个数据文件的路径、大小、SHA-256 全部一致；`private=True`，未登录访问返回 404；SDK 默认许可证 Apache-2.0；上传缓存已删除。

### 办公室量杯全量倒豆 100 条（2026-10-19，已发布）

- 实测量杯加 5.6 mm 红豆，600 Hz，118 次尝试 108 次合格，导出 100 条。共 40279 帧，3 路 640×480 视频。
- 独立复算：每条最后 30 帧里，672 颗豆子全部在目标杯内。官方加载器逐条解码了首尾帧。
- 已上传 ModelScope 私有仓库，逐文件核对 sha256 一致。
- 位置、格式和差异（legacy 格式：头部图像键是 `cam_head`，指令是自定义的一句话）见 `registry.json`。
- 用的令牌曾在聊天里出现过，已建议作废重建。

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

## 最近历史

- 2026-11-02：仿真平台「评测」加「模型管理」：模型按版本登记（差异、推理代码、PAI OSS 权重），提交评测改为选模型版本（PR #106，`68063e4`，已部署）。
- 2026-11-01：平台 API key（读 / 写、禁删、只改本账号的记录）；平台拆成阿里云网关 + `5090-2` 仿真后端 + `dsw-1` 数据集后端（PR #85），18:13 上线。
- 2026-10-31：物体建模 prompt 新增「泛化」一节（只对填了变体或运行时随机的登记，版本后缀 `-gen-v1`）。
- 2026-10-30：物体指令名称改为大类 + 中英文各 3 级，83 件完备物体写好并装共享库（95 个文件），平台物体卡片显示大类、详情列全族名称。
- 2026-10-30：办公室桌子按照片拟合成 1.186 × 0.590 × 0.715 m（原先验 1.20 × 0.62 × 0.68），升降柱和 `g1d` 布局 +3.5 cm，已装库，照片叠图 4.0 px；吧台现有照片修不了叠图，要补拍。
- 2026-10-30：平台四个完备场景（办公室、吧台、上海 / 深圳实验室）做完离线检查、RTX 照片对色、照片叠图、Isaac 验证和装库，并在平台标记。办公室、吧台的灯光按照片改过，吧台新版 Room（岛台、客区）进了共享库。
- 2026-10-30：数采平台权限按板块分开（系统管理员 / 仿真平台管理员·成员·访客 / 数据集管理员·查看），数据集管理员可在平台上编辑、新增数据集条目，数据集类型标签补色。
- 2026-10-29：物体指令名称：`description.json` 新增 `names`（中英文各至少 5 个，从简到详），给 54 件完备物体和 13 个关节瓶子写好（`scripts/objects/object_names.json`），指令模板的 `<标签>` 按语言取名称并跳过两个物体共有的名称；建模 prompt 升到 `real-object-v3`。
- 2026-10-28：物体建模 prompt 升到 `real-object-v2`：实物标签必须从照片做贴图，交付同视角照片对照图；v1 确认需重新确认。

- 2026-10-28：量杯新增 4 个泛化变体 `00002–00005`（同截面，改高度和颜色），`check_object` 全部 OK，已放上数采平台（待审核）。
- 2026-10-28：PR #31–#34 合进 `main`（泛化维度与综合等级、物体资产库分组与审核、塑料马克杯变体、吧台岛台），数采平台部署到合并后的 `main`。
- 2026-10-28：塑料马克杯 `plastic_mug` 补 `measurements_mm`（误差 0），新增 5 个泛化变体 `00001–00005`，`check_object` 全部 OK。
- 2026-10-28：吧台场景按 6 张新照片加过道里的高吧台和绿色岛台（含吧凳、线形吊灯），去掉现场已撤的微波炉，白色圆桌改为 4 把椅子，天花板灯槽改为垂直于墙，右侧木柜墙和饮水机按正面照片重排，垃圾桶加照片贴花；脚本专家送杯后退改为 0.5 m 让出吧凳。`5090-2` 上 RTX 渲染、倒水送杯 1/1、送杯 2/4（另 2 个是抓杯失败，旧场景下一样）。
- 2026-10-27：深圳实验室（整层房间版、574 个评测布局）装进 `5090-2` 共享库；本仓库 6 个开着的 PR（#24、#25、#26、#28、#29、#30）合进 `main`，G1-D 夹爪默认改为 55 N / 3.6e4 并限速 0.064 m/s。
- 2026-10-27：深圳实验室场景按 8 张全景照片补成整层房间（角柱、吊顶 + 穿孔铝板天花和灯条、工位、升降桌、货架、椅子、电梯厅栏杆闸机），`5090-2` 上 RTX 渲染和量杯脚本演示通过。
- 2026-10-24：RSI 导入 ManiTwin 干扰物 390 个（尺寸去重、地面和桌面两道稳定性筛查）、Poly Haven 室内 HDR 40 张；T0 改为统计三套官方评测集（seed 0/1/2），材质成为新缺口（504 种里 494 种被评测用掉）。
- 2026-10-24：RSI 资产分池 `rsi/assets/pools.json`（规则 1 严格口径，T0 813 项），X5 布局生成器和平台接入分池、干扰物池、新实例、换色缩放白名单；`5090-2` 上 `hang_mugs_random` 10 个布局验证正常。严格口径下现成的房间、干扰物、新实例几乎为零，要造新资产。
- 2026-10-25：办公室西墙（有门的墙面）按用户指出的改成磨砂玻璃，门加白框、执手、刷卡器；Isaac RTX 渲染确认后装进共享库并部署。
- 2026-10-24：办公室场景的墙面、柜子、椅子按照片返工（南墙腰线白板墙板、窗台高度、玻璃展示柜 + 木门高柜 + 活动柜、两款办公椅、木纹贴图），离线检查和 15 视角叠图核对通过；`5090-2` 上 Isaac 渲染和三个 `g1d` 脚本演示通过后，经用户同意装进共享库，平台预览已换。
- 2026-10-24：吧台场景补天花板和客区顶部；平台重建的渲染图和 3D 模型不再先显示旧缓存；数采平台部署到 `0d8c8c3`（部署机上别人未提交的改动先存补丁、快进后放回，冲突两处手工合并）。
- 2026-10-24：吧台场景加左侧客区（3 张照片拟合，墙纸凹龛、两张圆桌、可推动的扶手椅刚体）；新增移动版配置 `g1d_counter_mobile` 和第一个移动操作任务 `g1d_deliver_cup_to_lounge`（吧台拿杯送到客区圆桌），脚本专家 seed 0 前 4 个布局 4/4；修复 `is_all_gripper_open` 对 G1-D 夹爪方向判反。
- 2026-10-24：RSI 协议初版 `rsi/AGENTS.md` + `rsi/rsi.example.yaml`：官方评测资产保留、只许泛化不许押题、数据方和评测方对抗且只经裁判交换分档成绩；统计出房间和杂物几乎全是官方保留资产。
- 2026-10-23：上海实验室 `real_scene3_lab` 的墙面不再贴照片，改成纯色饰面加门、白板、电视；角落放了一台由 URDF 烘焙的静态 G1-D（`usd/g1d.usdc`）。离线检查通过；10-24 在 `5090-2` 跑 Isaac 渲染和三个脚本演示，全部通过，经用户同意装进共享库并更新平台预览。
- 2026-10-23：数采平台任务抽屉加「泛化随机方案」，新增 X5 布局生成器 `scripts/datagen/x5_layouts.py`（接手另一会话未提交的实现；相机扰动改为只转角度，平移会让部分环境出图全黑）；`5090-2` 端到端验证 10/10 正常。
- 2026-10-24：Motus eps380 按真机数采对齐（站位、桌高 0.83、杯位、起始姿态、灰 / 蓝杯、1740 颗豆、按回合指令）后在上海实验室仿真测 20 个布局：0/20 成功，灰杯 6/10 有豆子进杯；G1-D 夹爪改为两指联动（控制层）。

- 2026-10-23：G1-D 夹爪限速每指 0.064 m/s（按真机遥操作数据），专家采集通过率不变（6/8 对 6/8），合爪 2 帧 → 5 帧。

- 2026-10-23：农夫山泉塑料瓶和 5 个变体加竖纹螺旋盖、程序绘制的贴图标签；另出能拧盖的 `Articulation/plastic_bottle`（旋转 + mimic 棱柱关节，两圈拧开），新增 `bottle_label.py`、`check_bottle_cap.py`。
- 2026-10-23：真机 Motus 倒豆模型（ModelScope `Vincia/WanVlmMask-G1DPourBeansGenEps222-AbsQpos16-30000`）在上海实验室仿真量杯倒豆 0/20（夹爪总是夹空）；新增 `g1d_lab_beans_collect`，收入 `scripts/g1d/remote_policy.py`。
- 2026-10-22：启动榜单冲分（20 天）：5090-2 建基线运行目录，拉齐官方 Assets、OpenWAM / pi0.5 官方 checkpoint 和两套推理环境，冒烟通过后启动两个模型 54 个任务的全量基线评测；确认 20 个榜单任务没有官方训练数据。
- 2026-10-22：深圳实验室倒豆 500 条（矮量杯或马克杯、300–600 豆、2–5 干扰物、严格整回合验收）采完、审计、上传 ModelScope 私有仓库 `ChongZheng/g1d_shenzhen_pour_beans_cup_or_mug_500`。
- 2026-10-22：实验室场景 `real_scene3_lab` 的工位桌、网椅、活动柜、文件柜、边桌、圆桌建成立体模型（`/Background/Furniture`），从墙面照片里抠掉；隔离目录里三个脚本演示通过后，经用户同意换进共享库（见「最近任务」）。
- 2026-10-21：G1-D 夹爪力反馈：指垫 ContactSensor，输出 `obs["gripper_force"]`（N），不进数据集；5090-2 上量杯 seed 0 通过，夹持时每个指垫 15–22 N。
- 2026-10-21：查了真机 Dex1-1（kp=5、kd=0.05、tau=0，每步超前 0.18–0.3 rad），估算每指约 55 N；仿真夹爪改成刚度 3.6e4、上限 55 N，量杯 seed 0/100/101 回归通过。
- 2026-10-21：物体的颜色、尺寸泛化改为仿真里按布局随机，不建新资产；形状、材质等仍建变体资产，平台上收进本体卡片（用户：泛化放到一个卡片下；能不能在仿真里随机改尺寸和颜色而不是新建资产；用户选定两个都做、随机值写进布局）。
  - 仿真：`RigidObject` 读布局条目的 `visual.color`（线性 RGB）绑一个 PreviewSurface，覆盖资产自带材质；有 `visual.color_parts` 时只换这些网格（保留标签、透明件）。`scale` 本来就从布局读、每次复位重设；新改的是 `LayoutManager.get_instance_bbox_vertices` 对刚体按 `scale` 缩放 metadata 包围盒（判据和脚本专家都用它，原来恒为未缩放值），`RigidObject.get_bbox` 同样处理。现有布局里刚体全是 scale 1（在 5090-2 元数据镜像里全量查过，只有流体豆子不是 1，流体不受影响），所以现有任务行为不变。
  - 布局：`build_asset.py` 新增 `RANDOMIZE`（按任务、标签打开 `{"scale": (lo, hi), "color": True}`）和 `randomize_objects`：按 `任务/seed 目录/序号` 定种子，等比缩放并保持立在桌面上，质量按体积换算，颜色在 HSV 里取（饱和度 0.45–0.9、明度 0.35–0.9）再转线性。**现有任务都没开**：开了会改它们的评测布局；倒豆任务按量杯固定腔体数豆子，不能缩放；`cup_grasp` 读的 metadata `contact_circle` 也没按缩放修正。这些值随 `additional_info/layout` 进每个回合（CONTRACT 已写）。
  - 平台：物体扫描新增 `variant_of`（`metadata.json`，或装库前的 `preview/check.json`，`check_object.py` 会透传）；卡片视图里变体不单列，本体卡片带「+N 变体」角标，抽屉列出变体（点开是变体自己的抽屉，顶部注明本体）；列表视图仍列全部并注明本体。泛化设置加「运行时换色」「运行时缩放 ±%」（`gen.rt_color`、`gen.rt_scale`，写进 `spec.json` 的 `generalization`），卡片显示「随机 颜色 · 尺寸 ±15%」；登记向导第 3 步分成「运行时随机」和「另建变体资产」两组，快捷要求改成材质、把手、不等比这类必须建资产的；建模任务文本相应分两段（运行时随机怎么在 `RANDOMIZE` 打开，变体要写 `variant_of`）。`scripts/objects/SKILL.md`、CONTRACT 同步。
  - 验证：本机 `check.sh` 32 passed 1 skipped（新增 `scripts/g1d/test_randomize.py` 进 `check.sh`：缩放后贴桌、质量、换色可复现、`color_parts`、默认关闭；`test_server.py` 加 `variant_of` 两种来源和 `rt_*` 写进 spec）。`5090-2` 隔离目录 `/data/robodojo-runs/obj-random-20261021-225540`（GPU 5，资产软链接自 `shenzhen-lab-20261021-125246`）：拾取布局把目标换成量杯，分别为 1.0 原色 / 0.85 + 随机色 / 1.05 + 随机色，`scripted_demo` 3 回合画面里颜色、大小都对，杯子全程立在桌上；3 回合都没抓起来，原尺寸基线也一样（拾取脚本抓不了这只量杯，与缩放无关）。在仿真环境里给 isaacsim 打桩直接调用 `get_instance_bbox_vertices`：刚体 ×1.2、流体不变。回归：原始量杯倒豆布局 `g1d_shenzhen_lab` seed 0 `success_rate` 1.0。本机浏览器：造一个 `variant_of` 指向 `measuring_cup/00001` 的测试变体（已删），卡片归组、角标、两个抽屉、建模任务文本、向导第 3 步都正常。
  - 顺带修了上一条提交里 `server.py` 第 4 行超长（检查后才改的文档字符串，已进 `main`）和 `layout_manager.py` 一处老的 UP038。
  - `4f8cccf` 快进推 `main` 并部署：`5090-2` 从 `e4552a2` 快进（部署机 `HANDOFF.md` 的另一会话改动先存 `.cache/handoff-local-20261021-235903.patch` 再放回），重启后扫描正常，未登录 `/api/info` 401。线上还没有登记过 `variant_of` 变体或运行时随机，所以页面暂时看不出变化。
- 2026-10-21：场景卡片改用 Isaac RTX 渲染图做封面，场景抽屉顶部加可拖拽旋转的 3D 预览（用户：卡片放渲染的场景图，网页端 3D 预览）。新脚本 `scripts/scenes/export_glb.py`（只要 usd-core + numpy，本机可跑）把 `usd/scene.usda` 的可见网格（跳过 guide 碰撞体）连同 UsdPreviewSurface 材质和贴图转成 `preview/scene.glb`（Y 轴向上，节点名是 USD 路径）；`scripts/scenes/render_scenes.py`（GPU）只载场景、用场景自带灯光，从机器人一侧斜上方对准 `/World/Background`、`/Lights` 以外的部分（桌子和桌上物体），相机限制在地面范围内、天花板以下，写 `preview/render/sim.jpg`。平台扫描 `renders`、`model`，`/file` 放行 `.glb`；卡片封面优先渲染图，有模型的卡片带「3D」标记；抽屉用 three.js 0.169（浏览器按需从 `registry.npmmirror.com` 加载，importmap，不进仓库）+ OrbitControls：左键旋转、右键平移、滚轮缩放，不能转到地板以下，「隐藏房间」（墙、天花板、背景家具，地面保留）、「重置视角」、「全屏」；墙和天花板单面朝内，从房间外看自动剖开。抽屉每次重绘时把活的查看器节点放回原位，关抽屉或切走时释放 WebGL。`5090-2` 隔离目录 `/data/robodojo-runs/scene-render-20261021-222151`（GPU 5，只拷了场景目录和脚本）渲出 5 个场景，逐张看过；GLB 0.03–2.7 MB。验证：`check.sh`（29 passed 1 skipped，新增 `GlbTests` 和场景 `renders`/`model` 扫描、`.glb` 下载）、新脚本 ruff；本机浏览器 5 个场景都加载、贴图和透明材质正常、模拟拖拽能转、隐藏房间、切换场景后只剩一个画布、关抽屉后画布释放。`real2sim/scenes/SKILL.md`「接入和登记」和平台建模任务文本加了这两步。`e4552a2` 直接快进推 `main` 并部署：`5090-2` 从 `01e50fe` 快进（推临时分支再 `--ff-only`，部署机 `HANDOFF.md` 的另一会话改动先存 `.cache/handoff-local-20261021-222905.patch` 再放回），5 个场景的 `scene.glb` 和 `render/sim.jpg` 拷到部署机同一路径，重启后扫描到模型和渲染图，未登录 `/api/info` 401。没有登录线上页面看（没有账号密码）。
- 2026-10-21：登记向导（物体、场景、任务、本体、评测）误关不再丢内容（用户：点到左边区域填的都没了）。抽屉关闭或切走时（点遮罩、Esc、关闭按钮、点别的行、换页面），如果表单相对刚打开时有改动、选了照片或物体 / 场景 / 任务，就把抽屉节点和向导状态（当前步骤、照片、各选择框的列表）暂存在页面内存里，并提示已暂存；再点同一个登记按钮原样恢复，顶部提示「已恢复上次没提交的内容」和「清空重填」。提交成功后清掉暂存。只存在当前页面，刷新浏览器就没了。验证：ruff；本机浏览器：物体向导填两步后点遮罩、重开恢复（步骤、名称、质量、类别），换页面后仍能恢复，清空重填得到空表；没改动的表单关闭不暂存；任务向导选了物体后按 Esc、重开恢复，提交后暂存清空。
- 2026-10-21：数采平台新增「模型评测」选项卡（用户：提交评测任务，给定模型、部署代码和要测的任务，负责 Real2Sim 的同学交给 coding agent 部署和评测）。提交向导三步：① 模型名称、版本、框架、checkpoint 位置、部署代码（必填）、训练数据，接口（本体、动作空间、图像输入、指令语言）、推理环境、显存、动作块；提示仓库公开、不要填凭据；② 任务（带预览的搜索框，至少一个）、可选限定场景、泛化等级（默认 L0、L1）、每个任务 × env 配置的布局数（默认 50）和重复次数（默认 3）、是否加脚本专家对照；③ 截止、优先级、评测负责人（可空，等认领）。编号 = 模型名 slug + 日期，同时是 eval_result 里的策略名。写 `real2sim/evals/<编号>/request.json`；提交人由服务端按登录账号写，后续更新不能改，新申请状态为「待受理」。抽屉：部署与评测任务文本（隔离目录、凭据不落盘、XPolicyLab 服务或 `--policy_module` 适配器、按 CONTRACT 对齐、冒烟后全量、颗粒任务用 `g1d_beans_collect`、同步 `eval_result/`、写 `result.json` 的格式、更新状态），受理（状态、评测负责人、评测记录），结果（`result.json` 的总成功率、按任务 × env 配置 × 等级的成功率 / 区间 / 专家对照、问题；以及 eval_result 里同名策略的回合，可跳质检），申请内容。datagen SKILL 补了这条流程。验证：`test_server.py`（申请写入、提交人不可伪造、状态和负责人更新、`result.json` 扫描、坏 id、删除）、ruff；本机浏览器：成员账号提交（校验、编号、任务搜索和预览）、模拟 `result.json` 后结果表和列表成功率、改状态为已完成。
- 2026-10-21：本体卡片加仿真渲染图。新脚本 `scripts/embodiments/render_embodiments.py`：按 `env/robot_manager/robot_config/<robot_name>.py` 把每个本体单独放在地面上（最低网格点落地，固定底座所以和臂姿无关），初始化并保持默认关节角后，按连杆实际位置加边距取景（`set_world_pose`，初始化前的 USD 包围盒和稳定后的姿态对不上，Franka 第一版被裁掉），写 `real2sim/embodiments/<id>/preview/sim.png`（不入库）。平台扫描 `preview/`：卡片封面优先用渲染图，抽屉分「仿真渲染」「实拍照片」。`5090-2` 隔离目录 `/data/robodojo-runs/embodiment-render-20261021-144517`（GPU 4；G1-D 资产复制自 `g1d-mobile-20261021`，X5 / Franka 从共享库拷贝，共享库未改；要设 `OMNI_KIT_ACCEPT_EULA=YES`）渲出 g1d、g1d_mobile、x5、franka 四张，拷到部署机同一路径。两版 G1-D 外观相同（移动版只多底盘自由度），靠「变体」区分。验证：`test_server.py`（renders 扫描）、ruff；四张图逐张看过。
- 2026-10-21：经用户同意，本会话把 PR #17（G1-D 桌面版 / 移动版，另一会话）合并进 `main`（`33c7157`）：在 `1d110fb` 上合并当时的 `main`，冲突在 `HANDOFF.md`、`README.md`、`_robot_info.json`、`CONTRACT.md`，都是两边各加内容，全部保留（CONTRACT 夹爪那条改为七个 G1-D 配置，HANDOFF 里桌面版配置数改为六个）；`check.sh` 27 passed 1 skipped（含 `test_g1d_body.py`）。直接推 `main`，PR #17 自动标为已合并。部署到 `5090-2`：平台服务用系统 Python 导入新 `build_asset.py` 正常，本体页出现 `g1d_mobile`（共 4 个本体）；部署机上和 `main` 一致的 `real2sim/embodiments/g1d/registration.json` 先挪开、快进后核对一致。另一会话的 worktree `../RoboDojo-g1d-mobile` 还停在 `1d110fb`。
- 2026-10-21：G1-D 分为桌面版 `g1d`（腰、升降可选动作键）和移动版 `g1d_mobile`（加差速底盘 `base_velocity`，虚拟平面关节），接口按官方 unitree_sdk2；`5090-2` 上两版 `body_probe.py` 和量杯回归通过（分支 `chongzheng/robot-g1d-tabletop-mobile`）。
- 2026-10-21：在线上平台代填 G1-D（`g1d`）的本体信息，内容全部取自本文件和配置：Unitree G1-D 桌面版、双臂 7 + 夹爪 1、Dex1-1 带相机夹爪、头部左眼 + 两腕部相机、30 Hz、`real2sim/robot/g1d_v4`；标定只有相机标为已完成（fx≈279.5 / 314，误差 0.4–3.6 px），关节零位无记录，夹爪和动力学未做，记录里写明原因和标定工具包未接入。署名「种政（agent 代填）」，负责人 chongzheng；`real2sim/embodiments/g1d/registration.json` 拷回入库。从这次起，按用户要求不再开 PR：仍在 worktree 短分支上改、本机跑检查、变基到最新 `origin/main` 后快进推送（不强推）。
- 2026-10-21：数采平台新增「本体管理」选项卡（用户：G1-D 至少有桌面版和移动版两个本体了）。本体 = `env/robot_manager/robot_config/` 里的每个 robot_name（现在 g1d、x5、franka；PR #17 合并后 g1d_mobile 自动出现），加平台登记的本体；同一本体在各场景的站位配置（`env_cfg/robot/*.yml`）算一个，列出站位、臂 / 末端维度（`_robot_info.json`）、根节点位置、加载它的 env 配置和场景、有布局的任务和采集回合。抽屉可传照片，填名称、型号、变体、负责人（账号）、自由度、末端执行器、相机、控制频率、URDF 来源、真机、备注，以及相机 / 关节零位 / 夹爪 / 动力学四项标定状态和记录；流程 = 仿真接入、站位配置加四项标定。录入写 `real2sim/embodiments/<id>/registration.json`。「登记本体」两步向导给还没接入仿真的本体用，生成接入任务文本（URDF 转 USD、robot_config / robot_class / env_cfg/robot / `_robot_info.json`、对齐 CONTRACT、5090-2 关节探针）。顺带修复：抽屉里连续改两个字段时，第二次保存基于旧数据覆盖了第一次（`onFieldChange` 先在本地记录生效再保存）。验证：`test_server.py`（新增 `test_embodiments`、本体登记 / 照片 / 删除）、ruff；本机浏览器：三张本体卡片、G1-D 抽屉的 5 个站位、连续改三个字段都保存、登记新本体生成接入任务。PR #23 合并（`31ef96a`）并部署。
- 2026-10-21：按平台登记新建深圳实验室场景 `real_scene5_shenzhen_lab`（env 配置 `g1d_shenzhen_lab`），卷尺定尺度，5090-2 上 `build_asset.py` 和脚本演示通过，经用户同意装库（不含量杯任务布局；装进的是迁移前的旧库，5090-2 共享库待补）；修 `build_asset.py` 相对 `--assets` 时的软链接问题。PR #22 合并（`2975b4a`）并部署到 `5090-2`。
- 2026-10-21：登记任务的评测保留物体改为跟着角色走（用户：每个角色都要有候选和保留，干扰物也要有）：第 2 步每个角色分「训练候选」「评测保留」两个选择框，干扰物分「训练用」「评测保留」，去掉单独的「评测保留实例」栏；已是训练候选的物体不能再选为保留，反之亦然（保留的必须是训练里没见过的）。L3 只在选了保留物体时开启（多候选、干扰物只算训练多样性）。「目标布局数」改名「评测布局数」并注明只用于评测、训练数据量看合格回合目标。`registration.json`：角色和 `distractors` 各加 `holdout`，去掉 `holdout_objects`。顺带修复 PR #15 把 PR #14 的两处改回旧版的问题：实现任务文本里的杂物类别、抽屉里的「含杂物库：类别」（登记文件的 `clutter_categories` 一直正确）。验证：`test_server.py`、ruff；本机浏览器：两栏选择、双向互斥提示、L3 依据、评测布局数、实现任务文本和抽屉摘要。PR #21 合并（`d5db8aa`）并部署。
- 2026-10-21：PR #19 合并（`2944698`）并部署；部署前删掉了部署机上和 `main` 内容一致的未跟踪 `real2sim/tasks/g1d_pour_beans_any_cups/registration.json`（sha256 核对过）。线上第一个场景登记 `real_scene5_shenzhen_lab`（深圳实验室，B5-2L，种政 10-21 12:08 登记：6 张照片、卷尺桌面 75 × 120 × 60 cm、厚 2 cm、四条腿白色圆角桌、储物柜 75×120×45 cm 金属、顶部条形面光源）拷回入库，照片走 LFS。还没建模，没量机器人站位，也没有标定板；部署 PR #21 时已核对一致、挪开后快进并放回真实照片，部署机上现在是跟踪文件。
- 2026-10-21：登记任务的泛化等级不再手动勾选，按前面的选择自动开启（用户：干扰物、换物体、选场景本身就是泛化，最后一步重复）：L0 始终开；L1 = 第 4 步勾了位置或朝向；L2 = 第 3 步新加的「外观随机」（灯光、纹理、相机扰动）勾了任一项；L3 = 某角色候选物体多于 1 个、有干扰物或选了保留实例（保留实例挪到第 2 步）；L4 = 选了保留场景。第 4 步只显示各级开没开和依据，开启的级可改范围和目标布局数。`registration.json` 新增 `appearance`。另外三个登记向导对管理员不再强制「填完才能下一步」：跳过的项在底栏列出；提交前仍检查 ID（物体类别和编号、场景目录名、任务 ID），对管理员也生效；普通成员不变。验证：`test_server.py`、ruff；本机浏览器：管理员空表跳到最后一步、空后缀提交被拦、等级随选择开关、取消位置和朝向后 L1 关闭、L4 目标改 80 写进登记；场景向导管理员可跳；普通成员三个向导都被拦在第 1 步。
- 2026-10-21：按用户口述在线上平台代登记任务 `g1d_pour_beans_any_cups`（任意杯子倒红豆）：源杯 / 目标杯各从 8 个杯子资产里选（measuring_cup 0/1、plastic_cup 0、plastic_mug 0、paper_cup 0/1、water_cup 0、cup 7；不能同一实例），红豆 100–300 颗随机，倒完两只杯子直立放回桌面、两臂回初始姿态且夹爪张开。agent 补的部分：成功判据阈值（目标杯 ≥ 95%、杯子倾角 < 10°、关节误差 < 0.05 rad）、35 s、训练场景为 4 个已建模场景、L0 + L1（位置和朝向随机）、中英文各 5 条指令。直接在 `5090-2` 用 `server.Store` + `write_task_registration` 写入（署名「种政（agent 代登记）」，负责人 chongzheng），`registration.json` 拷回入库。还没实现；两只量杯和 plastic_mug 不在共享库，实现时要先补。部署机上这个文件是未跟踪的，下次快进部署前先删掉它（内容和入库的一致）。
- 2026-10-21：登记任务的位置随机移到第 4 步 L1（用户：位置泛化应属于泛化等级），第 2 步只选物体；L1 下勾「位置 / 朝向」，训练布局和 L1 评测集都按它们随机，范围仍由 coding agent 定，都不勾即固定摆放。`registration.json` 的随机字段从每个角色的 `randomize` 移到任务级 `randomize`。第 3 步场景不再每个场景一个下拉框（场景多了不好选），改为「训练场景」「L4 保留场景」两个搜索选择框：和物体选择共用组件（`PICK` 按键名区分物体和场景），带缩略图和悬停预览（桌面尺寸、env 配置、照片数），同一场景只能在一边，选进另一边自动移走；「加入全部已建模场景」一键加入。验证：`test_server.py`、ruff；本机浏览器：加入全部已建模场景、搜索、悬停预览、回车把实验室移到 L4 保留、L1 取消朝向后提交，登记和实现任务文本正确。PR #16 合并（`f717246`）并部署。
- 2026-10-21：登记任务的物体角色不再手填 x/y 范围和朝向角度（用户：不要人为定这么细），改为「每回合随机」两个勾选项：位置、朝向（默认都勾）。`registration.json` 的角色字段由 `xlim/ylim/yaw_deg` 换成 `randomize: ["position", "yaw"]`；实现任务文本让 coding agent 按可达范围（桌面物体 y≈[-0.55, -0.25]）、物体不重叠且留抓取空间、按抓取方式定朝向来设范围，L0 孪生仍固定摆放，范围写进任务配置和交付说明。线上没有登记过任务，不用迁移。验证：`test_server.py`、ruff；本机浏览器里勾选、取消、提交，看了实现任务文本和抽屉摘要。PR #15 合并（`e1b347c`）并部署。
- 2026-10-21：登记任务里的物体选择改为带预览的搜索列表（用户反馈：选的时候看不出是哪个）：输入名称、类别或 id 过滤，每行有缩略图，鼠标悬停（或方向键）在旁边浮出大图卡片（名称、id、尺寸、质量、入库状态；图取渲染图，没有就取实拍），回车或点击加入；已选标签带缩略图，悬停也能预览。干扰物的杂物库说明清楚了：它是共享资产库 `Object/RoboDojo/Clutter/`（95 类 193 个，`clutter.yml` 索引），任务配置的 `Clutter` 段引用它；勾选后列出各类别和数量，可只选部分类别（不选即全库），写进 `distractors.clutter_categories`。新接口 `GET /api/clutter` 从资产库镜像统计类别。杂物没有渲染图，只显示类别名。验证：`test_server.py`（`/api/clutter`）、ruff；本机用部署机的元数据镜像和主工作区的渲染图在浏览器里试了搜索、悬停预览、方向键 + 回车、标签预览、杂物类别写入登记。PR #14 合并（`99cf0b6`）并部署到 `5090-2`，线上镜像统计出杂物库 95 类 193 个。
- 2026-10-21：任务登记不再让用户写语言指令：第 1 步改为中文「任务定义」（必填）、指令转写数量 N（1–50，默认 5）和指令语言（中文 / 英文，可多选，每种语言 N 条）。`registration.json` 的 `instruction` 换成 `definition` 和 `instructions: {count, languages}`。实现任务文本要求 coding agent 从定义总结指令并转写（不加定义外的信息，第一条为规范说法），写进 `real2sim/tasks/<任务>/instructions.json`，由 `gen_instruction` 返回（`desc_manager` 每回合随机选一句），用户审过再批量采集。平台扫描该文件：任务流程新增「语言指令」阶段（条数够了才通过），抽屉显示已写的转写和条数。去掉「其他泛化」里的「语言指令改写」预设。线上还没有登记过任务，不用迁移。验证：`test_server.py`（新字段、扫描 instructions.json）、ruff；本机浏览器里校验（缺定义、N=0、不选语言都被拦）、提交、放一份 2 条的 instructions.json 后阶段显示不足、抽屉列出转写。PR #13 合并（`518ec9c`）并部署到 `5090-2`。
- 2026-10-21：任务负责人改为从平台账号里选（登记向导和任务抽屉都是下拉框，默认当前账号；存用户名、显示显示名）。新增所有登录用户可读的 `GET /api/members`（只有用户名和显示名，`/api/users` 仍只给管理员）；任务登记 JSON 的 `owner` 改为 `{username, name}`，取自任务记录顶层的 `owner`，不再放在 `reg` 里。线上还没有人填过负责人，不需要迁移。验证：`test_server.py`（成员接口对普通成员 200 且不含权限字段、登记 JSON 的负责人）、ruff；本机用非管理员账号在浏览器里看了两处下拉并保存。PR #12 合并（`fc0a742`）并部署到 `5090-2`，重启后未登录 `/api/members` 401、公网页面 200。
- 2026-10-20：数采平台新增「登记任务」四步向导（新建或给已有任务登记泛化方案：物体角色和候选物体、干扰物、训练 / L4 保留场景、L0–L4 等级和范围、其他泛化），写 `real2sim/tasks/<任务>/registration.json`（PR #11，已部署到 `5090-2`）。
- 2026-10-20：数采平台新增「登记场景」三步向导（≥ 5 张照片 + 卷尺实测 + 站位、标定板、环境、灯光等），写 `real2sim/scenes/<场景>/registration.json`，抽屉生成建模任务文本（PR #10，已部署到 `5090-2`）。
- 2026-10-20：按平台登记新建耳机充电盒 `airpods/00000`（`make_airpods.py`，PR #7），实测尺寸和质量，`5090-2` 落地检查通过；经用户同意装进共享库，平台镜像已补上。
- 2026-10-20：物体流程在建好之后能自动推进了（用户反馈 airpods 建好后流程不动、物理检验不应全靠人工、「训练 / 保留划分」没用）。原因：平台只看资产库镜像，agent 在隔离目录建好、未装共享库时平台看不到；`check_object.py` 只打印结果；尺寸写成「（高 × 宽 × 厚）：a × b × c」时解析成乱码，和 `measurements_mm` 对不上。改动：`check_object.py --image-dir` 在 `preview/` 里和 `sim.png` 一起写 `check.json`（落地结果、质量、尺寸、`measurements_mm`、资产路径），agent 可补 `checks`/`notes`（碰撞、抓取、盛液、渲染）；平台扫描它，资产库没有时用它的质量和尺寸做核对，「建模」与「入共享库」拆开，物理检验取 `check.json`、人工结论优先；尺寸解析支持括号名 + × 分隔值；删掉物体的训练 / 保留划分（没有代码读它）。建模任务文本和 `scripts/objects/SKILL.md` 同步。验证：`check.sh`、`test_server.py`（新增 check.json 回退）、解析 4 种写法、本机浏览器用 airpods 的真实 metadata 造 `check.json` 看流程 3/5 和物理检验显示；`check_object.py` 只做了编译检查，没在 GPU 上跑。airpods 要在合并部署后重跑一次 `check_object.py --image-dir` 并同步 `preview/`，流程才会在线上推进。
- 2026-10-20：数采平台「登记物体」改成三步向导（分支 `chongzheng/platform-object-wizard`）：① 中英文名称、类型（类别由英文名自动生成，可改）、编号，多角度照片可拖放、可不传；② 实物测量（材质、颜色、质量、静摩擦、尺寸、外观、建模要求，可留空，但没照片时必须填尺寸）；③ 泛化：变体数量、允许变化的属性（颜色/材质/尺寸/形状）、泛化要求（可只写数量和要求，让 coding agent 设计参数）。`spec.json` 新增 `name_en`、`generalization`；物体抽屉可改英文名和泛化，「建模任务」文本按泛化设置要求在同类别后续空号建变体（不实测、标为泛化变体）。界面按 UI UX Pro Max skill（装在 `~/.claude/skills/ui-ux-pro-max`）的表单规范做了第二版：圆点连线步骤条、上标签两列网格、带单位输入、资产 ID 标签、大拖放区和方形缩略图、属性可选标签、数量步进器、泛化要求快捷示例、吸底操作栏；校验错误标在对应字段（`aria-invalid` 并聚焦），换步骤时聚焦首个输入，提交中按钮显示进度。验证：`test_server.py`（spec 新字段）、ruff；本机起服务在浏览器里走完三步（含 1280 宽和手机宽截图核对；校验、英文名转类别、拖放过滤非图片、提交、抽屉里改泛化写回 spec.json）。PR #5 合并（`8da8d30`），19:13 部署到 `5090-2`：推到临时分支再快进（线上未入库的登记改动不受影响），重启服务后页面和未登录 401 正常，隧道在。线上登记的 `measuring_cup/00001`（删 `IMG_4871.jpg`、新增 3 张照片和 `spec.json`，其中 `tempImageK59SQD.jpg` 与 `tempImageKLstnv.jpg` 内容相同）和 `plastic_mug/00000/spec.json` 拷回入库（分支 `chongzheng/platform-registrations-1020`）；合并后部署机要先删掉这些未跟踪的同名文件再快进。部署机上还有不明来源的未入库目录 `real2sim/scenes/g1d_green_table/`，没动。
- 2026-10-20：新增物体建模 skill `scripts/objects/SKILL.md`（按平台登记建实物孪生刚体资产：各层放什么、生成脚本和 `metadata.json`/`measurements_mm` 约定、`5090-2` 隔离目录验证、登记与提交），`CLAUDE.md`、README 和平台「建模任务」文本指向它。用只读子 agent 按它规划重建 `plastic_mug/00000` 做了两轮演练，按发现的问题修正（现有 `metadata()` 还不写 `measurements_mm`、外径要排除把手、一个脚本生成整族物体、老脚本参数是类别目录等）；里面的服务器说明并入了另一会话「服务器切到 5090-2」对这份文件的改动。没有在 GPU 上按它实际建过物体。
- 2026-10-20：数采平台图片和视频可以被浏览器缓存了（用户反馈每次打开都要重新加载，很慢）。原因：`/file` 不带 `Cache-Control`、`ETag`、`Last-Modified`，浏览器每次都整张重下；经隧道实测约 400 KB/s，物体页 63 张渲染图约 9.8 MB。现在 `/file` 带 `ETag`（mtime + 大小）和 `Last-Modified`，`Cache-Control: private, max-age=60, stale-while-revalidate=604800`，`If-None-Match` 命中回 304；页面本身 `no-cache`，部署后立即生效。服务端改为 HTTP/1.1 长连接（空闲 60 s 断开；在读请求体之前就拒绝的回复带 `Connection: close`，416 带 `Content-Length: 0`，视频拖动断开时关连接）。验证：`test_server.py`（新增 ETag/304、页面 no-cache、同一连接连续 416/200/304、未登录上传关连接）、ruff 0.11.7；浏览器里第二次打开物体页，68 个文件全部来自缓存，传输 0 字节（第一次 9.8 MB）。未做：缩略图（服务器系统 Python 没有 Pillow，标准库解不了图片），首次打开仍要下原图。
- 2026-10-20：学校场景和杯盘上了数采平台：部署仓库已在 `aea8d4a`（另一个会话部署）；补了场景的 LFS 文件，场景预览图（两张源孪生渲染转 jpg、一张 Isaac 头部画面）放在部署机的 `real2sim/scenes/real_scene4_school/preview/`（不入库），物体渲染图放在 `real2sim/objects/Rigid/paper_*/*/preview/`，元数据放进资产库镜像；重启服务后用平台的扫描函数核对：场景关联 `g1d_school`、已构建、3 张预览；5 件物体都有生成脚本、质量、尺寸和渲染图。页面要登录，没有在浏览器里看。
- 2026-10-20：接入学校实验室绿幕桌（`real_scene4` / `g1d_school`）和纸杯、纸盘资产，来自同事的 MuJoCo 孪生（PR #2）。
- 2026-10-20：采集、评估流水线规范化合并进 `main`（PR #1）：数据契约、通用采集流水线、场景工具、Agent 文档和 CI。
- 2026-10-20：随机朝向那批 100 条数据私有上传 ModelScope（`4562fb4`）。
- 2026-10-19：随机倒豆手、杯子偏航和大范围杯位（`a1b6db5`），修复量杯在倒豆循环里的豆子计数；按这套设置采完 100 条，左右手各 50（`353730a`）。
- 2026-10-19：100 条量杯数据上传 ModelScope 私有仓库；平台的物体登记简化（取消角色字段，尺寸改为自由文本）。
- 2026-10-19：用实测量杯重采 100 条；夹持点从杯口下 32 mm 改为 45 mm（高杯在夹爪里会转动）。
- 2026-10-19：量杯、塑料马克杯、红豆按实测重建；红豆改用等体积的 5.6 mm PBD 颗粒，0.1 g。
- 2026-10-19：新增数采平台（场景、物体、任务、质检、Sim↔Real 指标），加了账号、管理员和物体照片，部署到 `5090-2`。
- 2026-10-19：旧量杯加 4 mm 豆子的 100 条批次被取代（导出停在 8 条）。
- 2026-10-17：新任务 `g1d_pour_beans_measuring_cups`；接入带相机的 Dex1-1 夹爪；新增三个塑料杯资产。
- 2026-10-16：三个场景各自成为 env 配置并装入共享库；自建资产移到 `real2sim/`；相机按棋盘格和真机画面重新标定；新任务 `g1d_pour_beans_cup_to_cup`。
- 2026-10-14：倒水任务改为倒红豆；修复拾取和叠块（TCP 雅可比、线性 PD 定心）；重建实验室场景。
- 2026-10-13：搭建服务器环境，接入 G1-D + Dex1；冷水壶资产，以及流体检查只能走 CPU 状态管线。


## 2026-11-04 PR 整合来源交接

以下为来源分支记录；历史仿真结果未在本机重跑，生产部署状态以主线原有记录为准。

Cloud Agent 环境（本会话，`cursor/cloud-agent-env-ec5e`）：给 Cursor Cloud Agent 装 CPU 开发环境，不装 Isaac Sim。`python` / `ruff` 0.11.7 / `pytest` 来自 `/opt/robodojo-venv`（Python 3.12）；`install` 拉取 Aurora 的 LFS 网格和 `XPolicyLab`（depth 1）；开机在 8765 起数采平台，账号要自己 `--add-user`。官方 `Assets/` 不下载，任务页会提示缺 `Assets/Object/`。验证：同一条 install 连续两次成功；`bash scripts/check.sh` 199 passed、5 skipped；本机平台登录后新建只读 API key，总览扫到 160 个物体、19 个 G1-D 任务。入口：`AGENTS.md`「Cloud Agent environment」。仿真评测仍在 `5090-2`。


### PR 来源分支交接摘录

以下为来源分支记录；历史仿真结果未在本机重跑，生产部署状态以主线原有记录为准。

本次会话分支：`chongzheng/objects-cup-bean-hold`（worktree `../RoboDojo-cup-beans`，基于 `origin/main@06c7142`）：共享库 138 件杯子装豆检查，128 件能装（「最近任务」第一节）。
### 共享库杯子装豆检查：138 件 128 件能装（2026-11-03，`chongzheng/objects-cup-bean-hold`）

- **目的**：用户问倒豆能用多少个杯子（含 AgiBot GenieSim、NVIDIA SimReady），要把没验证过的都验一遍能不能装豆子。
- **新脚本** `scripts/objects/check_cup_holds_beans.py`（Isaac，`--device cpu`，PBD 仍在 GPU）：参数是 `Assets/Object` 下的物体目录，任意来源都行；SimReady 没有 `object.usd(z)`，加载目录里唯一的顶层 `.usd(a)`，刚体从几何子节点挪到根节点（`RigidObject` 的要求）。流程：杯子作为动态刚体先站 0.5 s，记倾角（`stands`）；然后固定住（kinematic，相当于目标杯拿在手里：动态时 20 g 的塑料杯会被 30 g 落下的豆子砸倒，结果每次都不一样）；从碰撞体打竖直射线得到高度图，从图边做 priority flood 算每格的溢出高度，低于溢出高度 1 cm 的格子是杯腔（凸分解碰撞块之间的接缝会漏射线，只有和图边连通的空格才算杯外）；把任务同款红豆（`RED_BEAN_PHYSICS`，约 200–250 颗）倒到杯腔最大内切圆的圆心，3 s 后数落在杯腔格子上方且低于溢出高度、或在内收杯沿下面的豆子，≥ 95% 算 `pass`。输出 `metrics.json`、每个杯子的 `cavity/<n>.npz`（高度图、溢出高度、杯腔，相对杯子根节点）和俯视图。
- **结果**（`real2sim/objects/cup_beans_check.json`；运行目录 `5090-2:/data/robodojo-runs/cup-beans-20261103/`，`all/` 和 `all_b/` 是两张卡上各跑一遍，138 件通过与否和数字完全一致）：
  - Real2Sim 自建 60/60。
  - RoboDojo 官方 26/27：`Clutter/cup/00000`（Togepi 造型杯）94.7%，左侧有少量豆子跑到杯外，刚好低于阈值。
  - GenieSim 12/18：9 个 `benchmark_beer_mug` 都把杯里的啤酒建成了实体，杯腔只剩上面 11–68 mm（杯高 17–26 cm），5 个判不过，4 个过了也只能装一点；`iros_trash_iros_paper_cup` 是揉皱的纸杯（开口 10 mm）。`benchmark_cup` 5 个、`genie_markcup`、`genie_papercup`、`iros_pen_cup` 都能装。
  - SimReady 30/33：`dishware_mug_a01` 的碰撞体没写近似方式，运行时整个杯口封死；`kitchenware_cup_d01` 的 SDF 碰撞体只有杯底、没有杯壁（射线全打在 1 mm 高处），豆子从杯壁穿出去；`dishware_cup_paper_stacked_a01` 是一摞纸杯。`kitchenware_mug_d01` 是圆底，自己放着斜 22°（138 件里唯一站不稳的），但能装。
- **仍要注意**：SimReady 杯子任务加载器读不到（`layout_manager` 只认 `object.usdz` / `object.usd`），要用在任务里得先转成 `object.usd(z)`（刚体放根节点、补 `metadata.json` 的 `physics.size`/质量）；GenieSim 和 SimReady 的质量 / 摩擦是源模型参数或缺省（脚本里缺省 0.2 kg）。这次只验了「固定住能装、不漏」，没验抓取、倒出和动态下的稳定性。
- **验证**：上面两遍全量 GPU 运行（GPU 7、GPU 3，各约 2 分钟）；早期版本的判据问题（按网格顶点找杯口、按圆口半径算、接缝漏射线、杯沿下的豆子、动态杯被砸倒）都在单独的小批量里对照截图改过。本机 `bash scripts/check.sh`（uv 临时环境、ruff 0.11.7）201 passed、4 skipped。
- **下一步入口**：`scripts/objects/check_cup_holds_beans.py --out <dir> <物体目录...>`；`cavity/<n>.npz` 就是专家脚本要的每杯杯腔数据（杯口高度、开口、容积），可以从这里接成按杯子的倒豆参数。



### PR 来源分支交接摘录

以下为来源分支记录；历史仿真结果未在本机重跑，生产部署状态以主线原有记录为准。

同日另一会话分支：`chongzheng/dsw-isaac-env`（worktree `../RoboDojo-dsw-env`，基于 `origin/main@96466f8`）：`dsw-share1`（8×H20）装好 RoboDojo 仿真环境，环境、源码和离线 wheel 备份到 NAS `/mnt/workspace/robodojo-env/current`，新实例 `bash /mnt/workspace/robodojo-env/current/restore_env.sh` 约 2 分钟恢复；11-04 实测 H20 8 卡 × 8 进程，查到同卡同时启动会卡死，`run_batch.py` 改成同卡逐个启动加启动超时重启，`scripts/datagen/SKILL.md` 写进 DSW 用法和这些坑（「最近任务」第二节，[PR #169](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/169)）。
- **服务器**：仿真主要用 `5090-2`（8×5090）。`dsw-share1`、`dsw-share2`（PAI DSW，各 8×H20，多人共用）11-03 起也能跑仿真：环境 `/root/miniconda3/envs/RoboDojo`、源码 `/root/RoboDojo`、资产 `/data/robodojo-assets`（从 NAS 资产库还原），NAS 备份和恢复见「最近任务」第一节。`dsw-1` 没有 GPU，跑不了 Isaac Sim。
  - 5090 每张卡最多 4 个仿真进程（每个约 6.6 GB，8 个会撑满 32 GB 卡死）；单进程时 GPU 大部分时间空等 CPU，4 个进程单卡吞吐约 3 倍（11-02）。H20（96 GB）每卡 8 个，同卡必须逐个启动（`run_batch.py` 已处理，11-04）。
### dsw-share1 的 RoboDojo 仿真环境和 NAS 备份（2026-11-03 晚，`chongzheng/dsw-isaac-env`）

- **用户要求**：测 DSW 能不能跑 Isaac Sim；能的话装完整评测环境，把安装要的东西备份到 NAS，以后直接复用。
- **机器**：`dsw-1` 没有 GPU（无 `/dev/nvidia*`）。`dsw-share1` 8×H20（驱动 580.95.05，Vulkan ICD 和 `libnvidia-rtcore` 都在，CUDA 13.0 的 nvcc），多人共用、卡常被占，先 `nvidia-smi` 挑空卡。`dsw-share2` 同样配置（见下）。H20 没有 RT 核，但 Isaac Sim 5.1 的 RTX 相机渲染正常（只有 DLSS 帧生成不支持的警告）。两台 DSW 的 `/mnt/workspace` 是同一个 NAS（`10.10.10.205`），长期资产库 `/mnt/workspace/r2s-assets` 两边都能读。
- **安装**（按 `scripts/install.sh` 的步骤，下载换了来源）：外网很慢，`download.pytorch.org`、`pypi.nvidia.com`（跳到 `pypi.nvidia.cn`）单连接 1–2 MB/s，GitHub git 克隆会断。pip 默认的阿里云内网镜像 `mirrors.cloud.aliyuncs.com` 约 20 MB/s，但没有 cu128 的 torch，Isaac Sim 5.1 在上面只是占位源码包。做法：Isaac Sim 的 39 个 wheel 和 cu128 的 torch / torchvision / torchaudio 用分段并发下载（32 路，约 57 MB/s；CDN 没缓存的段慢）再 `pip install --find-links`，其余依赖走阿里云；子模块按 gitlink 固定提交（不是 `install.sh` 的 `--remote`）从本机 `git archive` 中转，IsaacLab 用 codeload tar 包；然后 `install.sh --from isaaclab` 装 IsaacLab 和 CuRobo（CuRobo 默认不编 CUDA 扩展，nvcc 13 不影响）。版本：isaacsim 5.1.0.0、isaaclab 0.54.3、torch 2.7.0+cu128、numpy 1.26.0、warp-lang 1.11.0，`pip check` 剩下的冲突和 `install.sh` 的版本钉一致。
- **资产**：`scripts/dsw/restore_assets.py`（新）按资产库清单从 NAS 的 blobs 复制到 `/data/robodojo-assets`（和 `5090-2` 同一路径，清单里 5152 个绝对软链接指向这里），写 `Assets/.r2s_release.json`（格式同 `asset_client.py sync`，以后可以用 `asset_client` 增量同步）；第 3 版 102909 个文件 120 GB，约 600 MB/s，3 分钟左右。`/root/RoboDojo/Assets` 软链到 `/data/robodojo-assets/Assets`。资产库里 `g1d` 的布局只有 seed 0、1、2、900（积木任务的 640 等只在 `5090-4/6` 的运行目录里）。
- **NAS 备份** `/mnt/workspace/robodojo-env/20261103-96466f8/`（`current` 指向它，共约 16 GB）：`env-RoboDojo.tar.zst`（8.1 GB）、`miniconda3-base.tar.zst`（没有 `/root/miniconda3` 时用）、`src-RoboDojo.tar.zst`（`main@96466f8` 含 LFS 文件和三个子模块，`.source_commit`、`.submodule_commits` 记版本）、`wheels/`（离线 wheel，从零重装用）、`pip-freeze.txt`、`conda-explicit.txt`、`SHA256SUMS`、`restore_env.sh`、`restore_assets.py`。环境和 IsaacLab、CuRobo 的可编辑安装都记了绝对路径，所以只能恢复到 `/root/miniconda3/envs/RoboDojo` 和 `/root/RoboDojo`。
- **恢复**：`bash /mnt/workspace/robodojo-env/current/restore_env.sh`（`SKIP_ASSETS=1` 不还原资产），目标路径已存在时拒绝运行；补装缺的 apt 包，解包，还原资产，最后跑 `doctor`。
- **验证**：dsw-share1 上最小场景（方块下落 + 相机）物理和渲染都对，240 步约 39 帧/秒；`robodojo.sh doctor --skip-policy` 14 项通过、0 项失败；`collect.py --task g1d_sort_blocks_by_color --env-cfg g1d --seed 900 --layout-ids 0` 脚本专家一条 `accepted=True`、1072 帧、三路相机（约 10 分钟，启动约 70 秒）。把装好的目录挪开后用 `restore_env.sh` 从 NAS 恢复：2 分 15 秒，`doctor` 同样全部通过，恢复后的环境重跑同一条采集，结果一样（`accepted=True`、1072 帧）。本机 `bash scripts/check.sh`（uv 临时环境，Python 3.11）通过。
- **dsw-share2**（11-04 早上）：本机 `known_hosts` 原来没有它（`123.56.183.38:10052`），用 `StrictHostKeyChecking=accept-new` 加入（ED25519 `SHA256:x2dRb/avtRFlXWybEOfWBC7wBJMKCCv893wIlP8vxb8`）。全新实例上 `restore_env.sh` 从 NAS 恢复（含资产库第 4 版 120 GB）4 分 33 秒，`doctor` 全部通过，环境留在那里可用。
- **H20 吞吐实测**（dsw-share2，积木分拣 seed 900，每进程 1 个布局，`CUDA_VISIBLE_DEVICES` 单卡；GPU 0–3 上同时各跑 1 / 4 / 8 / 12 个进程，25 条全部合格）：每卡吞吐 1.71 / 5.04 / 6.63 / 7.49 帧/秒（1× / 2.9× / 3.9× / 4.4×），GPU 利用率 34% / 81% / 88% / 89%，显存 5 / 20 / 39 / 59 GB，CPU 稳态负载约 30。和 5090 不同，H20 上多进程时瓶颈是 GPU（渲染），每卡 8 个进程比较合适（`run_batch.py --per-gpu 8`），再加收益很小。四组同时启动时负载到 231（162 核），耗时里含被拖慢的启动，单进程 628 s（dsw-share1 单独跑 373 s），数字偏保守。
- **8 卡 × 8 进程**（dsw-share2，11-04，64 个进程各 2 个布局）：第一次每秒起一个进程，64 个里 35 个永久卡在第一次取相机画面（py-spy：`EvalEnv.setup_scene` → `ObsManager.get_obs` → `TiledCaptureManager.step` → `CameraView.get_data` 里的 warp launch，CPU 100%、GPU 利用率 0、日志刷 `zenity: not found`、没有 Xid，SIGTERM 无效只能 `kill -9`），根因没查清。第二次同卡逐个启动（前一个日志出现 `env0 step:` 才起下一个，240 s 没出现就重启）：0 次卡死，64 个进程全部进入仿真用了 21 分钟（同卡第 1 个约 50 s 走出第一步，第 8 个约 160 s），稳定后整机约 70 帧/秒（每卡约 8.75），约 230 回合/小时，GPU 利用率 95–100%、每卡 30–36 GB，CPU 负载 100–290；写完的回合全部合格。
- **`run_batch.py`**（11-04）：同卡一次只有一个 worker 在启动（`assign` 的 `starting`），`--start-timeout`（默认 300 s）内日志没有 `env0 step:` 就杀整个进程组、重排这一块，最多 3 次，`status.json` 记 `startup_hangs`。5090 上也生效，只是启动慢一点。`SKILL.md` 加了 DSW 机器和 H20 吞吐、H20 用 `--per-gpu 8`、这个卡死、ssh 里 `pkill -f` 杀掉自己、阿里云镜像。验证：本机 `bash scripts/check.sh`（uv 临时环境）203 passed；dsw-share2 上用假 worker（每块第一次故意卡住）测超时：4 块各杀一次后重跑，8/8；真仿真 2 卡 × 8 进程、2 个分片 × 8 个布局、`--chunk 1`：16/16 合格、退出码全 0、0 次卡死、约 19 分钟。测试目录、分片和测试写进 seed 900 的 `split.json` 都已删掉，dsw-share2 的 `run_batch.py` 还原成 `96466f8` 版。注意：`run_batch` 在候选 seed 目录没有 `split.json` 时会写一个（标成 train），在共享布局上试跑要记得删。
- **没做 / 风险**：没跑策略服务器的评测（`robodojo.sh eval` 要某个模型的策略环境，不在这套环境里）；日志里有 `g1d_dex1_physics.usd` 中 `d435_link` 等 visuals 的 Unresolved reference 警告，没查是不是 `5090-2` 上也有；资产库出新版本后，要重跑 `restore_assets.py`（只复制变了的文件）或 `asset_client.py sync`；Isaac Sim 第一次启动在新机器上要编译着色器，会慢一些。



### PR 来源分支交接摘录

以下为来源分支记录；历史仿真结果未在本机重跑，生产部署状态以主线原有记录为准。

## pick_bucket recorded-scene correction (2026-11-03)

- User rejected the old preview because initial basket/mango poses did not match collection. Previous probe15 evidence is obsolete for real-scene alignment and load-bearing diagnosis.
- Added `g1d_pick_bucket` and archived torso-frame source/camera/joints/SHA in `real2sim/tasks/pick_bucket/recorded_alignment.json`; do not confuse raw lift sensor zero with native lift joint zero.
- Basket is right and nearer than mango; root conversion includes the URDF torso/chassis +53.371 mm forward offset. Added the closed tabletop cable hatch.
- Normal native run `pick_bucket_recorded_alignment_gate` fails basket startup stability before any task actions. Full acceptance remains failed. All production stability checks enabled. Temporary diagnostic core hooks removed.
- Native circular basket 00014 and original elliptical task proxy differ in geometry; identity confirmation pending. Preserve measured native dimensions/mass and avoid silently resizing them. Native projected silhouette is still inconsistent with source frame 0. Camera remains a conditional fit.
- Review comparison/report are published under task preview; old evidence preserved separately. PR #144 stays draft. No shared asset writes or batch collection.

## 2026-11-03: pick_bucket native simulation review (Codex)

- Branch `codex/pick-bucket-20261103`, isolated worktree `/data/robodojo-runs/pick-bucket-implementation-20261103`, base `7b1383e`. User confirmed five stages: pick mango, place/release in basket, grasp handle, loaded lift, return to tabletop and release. Locked registration is preserved unchanged.
- Added TaskEnv/RewardManager integration, negative-tested ordered progression, bilingual instructions (5 each), joint-only expert with real-command limiter, single seed-0 L0 layout generation. Containment uses actual visible food mesh vertices; empty fully closed gripper cannot establish handle-grasp candidate.
- Actual native probe15: eval_time=1, success=0/1, three 640x480/30 FPS videos, 1713 frames (57.1 s) each, all fully decoded. Mango retained inside basket; loaded handle lift failed, maximum basket-bottom height 0.042 mm. Last progression stage 3 is a contact candidate, not proof of loaded grasp. This remains a research candidate; do not mark task physics passed or batch collect. Earlier failed probes and logs remain in the run directory.
- CPU: `bash scripts/check.sh HEAD` passed: 205 tests, 4 skips, 82 subtests. First failure was missing LFS payloads in this worktree; restored the 75 frozen Aurora meshes from the existing local LFS cache and verified their hashes before rerunning. No shared asset changes.
- Preview/report published via `r2s publish` to `real2sim/tasks/pick_bucket/preview`; native QC source `/data/r2s-platform/state/eval_result/RoboDojo/pick_bucket/scripted_demo/g1d_school/0_scripted/pick_bucket_native_review_20261103` (published through current r2s; current platform scans state/eval_result, not the older workspace directory). Code is not deployed: platform task runnable status still follows merged release.
- Next: inspect `real2sim/tasks/pick_bucket/preview/pick_bucket_right_wrist.mp4` and `output/pick_bucket_probe15_trace.json` (actual pad positions/opening). Resolve handle contact + IK reach before claiming the loaded lift and final return. Entry point `scripts/g1d/pick_bucket_demo.py`.

Integration: merged latest main `ff43388` into this branch; only HANDOFF conflicted. Retained main's platform/backup updates and this task's evidence. Native task/expert/reward source hashes are unchanged by that merge. Draft PR: https://github.com/Zheng-Chong/BanzhiFlywheel/pull/144




### PR 来源分支交接摘录

以下为来源分支记录；历史仿真结果未在本机重跑，生产部署状态以主线原有记录为准。

## 四套灵巧手 PR 与完整包交付（2026-11-04）

- 用户要求以 `Joker-of-Gotham <1211095767@qq.com>` 交付完整包并发 PR；已完成远程手动登录，并在本轮明确指示上传 PR，现按已准备方案发布草稿 PR 和完整交付。独立目录 `/mnt/data2/Codex-four-hands-pr-20261103/repo`，分支 `Joker-of-Gotham/feat-g1d-four-dexhands`，基于新取的 `origin/main@96466f8`。此仓库旧称 RoboRSR，GitHub 已重命名为 `Zheng-Chong/BanzhiFlywheel`。
- 原始物理录制基线 `2cf5b6d` 与密封 ZIP 均不改写。136 手轴、240 方向、126 接触组合通过；自由物体抓起/保持/释放 22/24，Wuji 2.1 双手球体保持失败，精确回置另列；不能冒充完整任务全过、真机标定或新主线上的物理重跑。
- 代码保留当前主线 `init_joints` / reset 改动，新增四模型注册、独立手轴动作、Inspire 联动及离线协议解码、原生法向接触观测、同帧导出与独立审计。CI 下载四模型 LFS、安装临时私有资产并运行新增 CPU 测试。源模型哈希和厂家来源保留，未改几何尺度或扩大碰撞排除。
- 完整包 4,802,377,091 bytes，SHA256 `9b6f211f910960b06098b682c73cefb17cc079c25cc27773be3af383874b6483`；发布 25 个较小分卷及重组脚本（原始 ZIP 不变），不将压缩包或原始 HDF5 放进 Git。摘要及选择见 `scripts/dexhands/evidence/20261103/`；[完整 Release](https://github.com/Zheng-Chong/BanzhiFlywheel/releases/tag/g1d-four-hands-validation-20261103) 与 [草稿 PR #168](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/168) 已建立；35 个附件大小及 SHA256 全部核对一致。
- 独立认证已确认 `Joker-of-Gotham` 有本仓库写权限；不使用 / 改动工作站 `yky666` 登录、全局 Git 配置、生产平台或共享资产。新分支专用手部 CPU 38 passed；同步主线后可运行的本机 CPU 207 passed、5 skipped、82 subtests passed。新 Python 文件51个 lint/format通过。全套 check 在私有 BanzhiFlywheelWeb 依赖门处被阻断（该账号对此子仓库404），XPolicyLab 下载另有网络断连；本机全套检查未通过依赖门；GitHub Actions 的 cpu job 已通过，可读取仓库 CI 配置的私有子模块。该 CI 不包含新的原生物理重跑。完整检查与权限限制记录在准备目录中；已获本轮提交授权；完整交付状态见该目录 publication_receipt.json；PR 保留草稿供人工审阅，未 merge。

### 三端分支历史对齐（2026-11-04）

- `origin/chongzheng/objects-names-all` (`51adfe42e036ca7e4e9016e91fe3458c3df66622`)：物体命名代码和登记与主线完全一致；保留主线最新交接。

### 三端分支历史对齐（2026-11-04）

- `origin/codex/object-image-fit` (`40742cf6e7d25860cc5740fd2ad0ff62f62bba30`)：白底物体完整预览已在 Web 子模块；不恢复已移除的旧页面。

### 三端分支历史对齐（2026-11-04）

- `origin/codex/surface-material-pools` (`aed56af5a1239fc4adf966514a7d9a01c183273b`)：材质白名单、场景过滤及测试已在主线；页面已迁到 Web 子模块。

### 三端分支历史对齐（2026-11-04）

- `origin/codex/sync-dataset-inventory` (`f8053538e3f84463687cb0fd0988ae6eaf9c0dcc`)：盘点页面、文档与测试已迁到 Web 子模块，保留较新的巡检与目录实现。

### 三端分支历史对齐（2026-11-04）

- `origin/chongzheng/platform-object-libraries` (`6554f6a54a2ccaa95f0d1e9ef84b5b83246ca564`)：hero 图片居中定位已包含在 Web 子模块，保持拆分架构。

### 三端分支历史对齐（2026-11-04）

- `0ff2bc46f96531b51ac92cc153811c03a08245e5` (`0ff2bc46f96531b51ac92cc153811c03a08245e5`)：5090-2 paper-knife 源码和登记已在主线；名称沿用更新的大类+三层名称契约。

### 三端分支历史对齐（2026-11-04）

- `b99556b75bf4e0244b6becd84c3b462edd9de396` (`b99556b75bf4e0244b6becd84c3b462edd9de396`)：5090-2 动态鞋带与纸球改动逐文件已在主线，保留新交接。

### RSI 多维组合出题整合（2026-11-04）

整合 rsi-exam-r4：新增 --combos 和多轴 levels、独立 seed，保留主线最新 GPU 隔离及 H20 启动说明。未运行考试或 GPU 实验；按 CPU 回归检查计划生成与 manifest。


## 2026-11-04 PR 整合来源交接

以下为来源分支记录；历史仿真结果未在本机重跑，生产部署状态以主线原有记录为准。

本会话分支：`chongzheng/beans-rigid-probe`（worktree `../RoboDojo-rigid-beans`，基于 `origin/main@96466f8`）：豆子从 PBD 球形粒子改成每颗一个椭球刚体：新物体类型 `granular`、变体任务 `g1d_pour_beans_half_cup_rigid`（红豆 / 绿豆 / 黑豆，每颗尺寸随机），原任务不动；豆子包还在运行目录，没进资产库（「最近任务」第一节）。
上一会话分支：`chongzheng/platform-assetstore-admin-only`（worktree `../RoboDojo-assetstore-admin`，基于 `origin/main@e9caa3f`）：「资产 · 资产入库」页面和入库记录只给仿真平台管理员，其他账号只看自己的提交（[BanzhiFlywheelWeb PR #2](https://github.com/Zheng-Chong/BanzhiFlywheelWeb/pull/2) + 本仓 [PR #165](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/165) 合并 `df917d1`；**11-03 19:4x 三处都已上线**：`r2s deploy df917d1`、`split.sh data` / `gateway 4b97377`）；「最近任务」第一节）。
### 刚体豆：新物体类型 `granular` 和变体任务 `g1d_pour_beans_half_cup_rigid`（2026-11-03 晚，`chongzheng/beans-rigid-probe`）

- **用户要求**：倒豆任务的豆子换成椭球形、尺寸和 `red_bean` 资产对齐，每颗大小随机，能换豆种和颜色（绿豆、黑豆）。用户选了「每颗一个刚体」、做成新变体（原任务不动）、从倒半杯派生并回归专家、比整回合耗时；绿豆 / 黑豆尺寸**用估计值，不实测**。PBD 做不到：碰撞只能是球，一个粒子系统只有一个半径。
- **做了什么**：
  - `env/scene_manager/objects/granular.py` `GranularObject`（布局 `Fluid` 段、`physics.type: granular`，`scene_manager` 注册）：从豆子包（`rigid_bean_probe.py --pack` 静置好的杯内位姿、每颗缩放和质量、凸包）取最低的 `count` 颗，一个 `Sdf.ChangeBlock` 写成每颗一个刚体（凸包碰撞 + 共用物理材质和 `UsdPreviewSurface` 颜色）。`get_particle_positions()` 和 PBD 同接口，计数和装填判据两种都能读；`grain`（平均体积、堆积率）给 `round_cup_shape.capacity` 算杯子能装几颗。复位把位姿和速度设回包里的。
  - 任务 `g1d_pour_beans_half_cup_rigid`（继承倒半杯，指令里的「红豆」换成布局的豆种）、env 配置 `g1d_lab_beans_eps380_rigid`（sim `g1d_beans_rigid_sim` = 原配置 + `use_fabric: true`）、datagen 插件、专家 `scripted_demo.py` 同一套倒半杯动作（容量按豆子算）、`prepare_pour_half_layouts.py --rigid`（l0 红豆；train 随机豆种、包绕杯轴转 90°·k）。
  - 豆种（**全是估计**，`prepare_pour_half_layouts.py` `BEANS`）：红豆 7 × 5 × 4.7 mm / 0.1 g，2930 颗；绿豆 0.78–0.84 倍、5000 颗；黑豆 1.15–1.45 倍、1350 颗。颗数都是堆到真机的 131 mm。每颗整体缩放 ±12%、各轴 ±4%，质量按体积。
- **踩过的坑**（都已修，写在代码注释里）：
  - PhysX 烘焙的凸包比点缩进约 0.35 mm，豆子互相压进去（之前 4400 颗、堆积率 0.83 是假的）：`rest_offset` 0.35 mm，堆积率红 0.55 / 绿 0.51 / 黑 0.59，颗数改成上面的。
  - 不走 Fabric 时每物理步每颗豆的位姿写回 USD、触发 Python 监听，2930 颗约 9 s / 控制步：sim 配置开 `use_fabric`；Fabric 只更新它挂上舞台时已有的刚体，所以 `initialize()` 里重新挂一次，否则豆子画面停在出生处。
  - `Sdf.CreatePrimInLayer` 给缺的祖先建的是 `over`，PhysX 跳过：先 `DefinePrim` 根；运行中加的刚体要 `flush_changes()` 后才能建视图。
  - **夹满杯时杯子被推出 2.3 cm、歪 20°，倒的时候豆子卡到 120° 才整堆滑出**：根因是求解迭代不够（4 次），一个接触岛里几千颗豆子 + 杯子 + 夹爪收敛不了。豆子 32 次位置迭代（`granular.ITERATIONS`，布局里 `iterations: 32`；PhysX 一个岛用其中最大的）后夹得稳、按真机节奏流出（89–93° 开始）。排除过：豆子质量（×0.1 照样推）、豆子和夹爪 / 整个机器人的碰撞（过滤后照样推；第一次过滤那回合没推是 GPU 物理不确定性造成的巧合，复跑就推）。GPU 分区数 32 也能夹稳，但倒的时候 25–44° 就洒了 13%。
- **结果**（`5090-2`，运行目录 `/data/robodojo-runs/rigid-beans-20261103/`，日志 `logs_demo_<id>.txt`，结果 `repo/eval_result/RoboDojo/g1d_pour_beans_half_cup_rigid/scripted_demo/g1d_lab/<seed>_scripted/<id>/`）：
  - 专家 6 回合成功 4：seed 960 布局 0（真机 L0，红豆，灰杯）成功；seed 961（train）布局 5 红 / 0 黑 / 1 绿成功，布局 3 红、2 黑失败。失败的两回合杯子都放回立好了，是洒出超了倒半杯定义的 5%（离开高杯的 24% / 26% 里 2% / 3% 没进目标杯，约 8% / 12%）；成功的洒 ≤ 4%。PBD 同一 L0 布局（`pbd951_0`）26% 出、26% 进。
  - 整回合耗时：只在单独跑时量过 4 次迭代（3:33，PBD 同布局 3:40）；32 次迭代都是和别人的任务挤着 GPU 跑的（红 / 黑约 5:00–5:30，绿豆 5000 颗 6:40），同负载下 32 次比 4 次只慢约 2%（10:36 / 10:21）。单独跑的 32 次耗时没量。
  - 探针（`output/n2930_rest/metrics.json`，2930 颗、0.35 mm 静止偏移）：倒出 2% / 25% 在 86.6° / 97.4°，真机 86–90° 开始、93–99° 约 25%。
- **豆子包没进资产库**：`Object/Granular/{red,mung,black}_bean/pack.npz` 和布局 seed 960（34 个 L0）/ 961（12 个 train）只在运行目录的 `repo/Assets` 覆盖层里（其余是共享库的软链接）；共享库没动。要给别人用，先走长期资产库提交（`BanzhiFlywheelWeb/ASSET_STORE.md`）。运行目录里 `env_cfg/tst_*.yml`、seed 962–969 是诊断用的，不进仓库。
- **验证**：上述 GPU 回合；本机 `bash scripts/check.sh`（uv 临时环境，ruff 0.11.7）204 passed、4 skipped。
- **下一步入口**：洒出偏多（rigid 2–3% vs PBD ≈ 0）：先看是落到目标杯沿弹出去（恢复系数 0.1 是估计）还是回正时甩出；豆子包入库；绿豆 / 黑豆的真实尺寸和质量。

- 三端核对补记：`chongzheng/beans-real-flow` 的标定、容量判据与专家均已在主线，冲突仅为保留新加入的可选 grain 参数；补齐合并历史，无代码回退。


## 2026-11-04 PR 整合来源交接

以下为来源分支记录；历史仿真结果未在本机重跑，生产部署状态以主线原有记录为准。

更新时间：2026-11-05
本会话分支：`chongzheng/task-pour-beans-plus`（worktree `../RoboDojo-beans-plus`，叠在 `chongzheng/objects-cup-bean-hold` 上）：倒豆子 Plus 任务、127 件杯子池、刚体豆子、按杯腔和特权信息动态调节的对倒专家（11-04 12 个布局 10 个倒成功）、五维泛化布局；下一步训练 / 基准布局的可行性过滤（「最近任务」第一节）。
同日另一会话分支：`chongzheng/beans-rigid-probe`（worktree `../RoboDojo-rigid-beans`，基于 `origin/main@96466f8`）：豆子从 PBD 球形粒子改成每颗一个椭球刚体：新物体类型 `granular`、变体任务 `g1d_pour_beans_half_cup_rigid`（红豆 / 绿豆 / 黑豆，每颗尺寸随机），原任务不动；豆子包还在运行目录，没进资产库（「最近任务」第一节）。
本次会话分支：`chongzheng/objects-cup-bean-hold`（worktree `../RoboDojo-cup-beans`，基于 `origin/main@06c7142`）：共享库 138 件杯子装豆检查，128 件能装（「最近任务」第一节）。
本会话分支：`chongzheng/platform-assetstore-admin-only`（worktree `../RoboDojo-assetstore-admin`，基于 `origin/main@e9caa3f`）：「资产 · 资产入库」页面和入库记录只给仿真平台管理员，其他账号只看自己的提交（[BanzhiFlywheelWeb PR #2](https://github.com/Zheng-Chong/BanzhiFlywheelWeb/pull/2) + 本仓 [PR #165](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/165) 合并 `df917d1`；**11-03 19:4x 三处都已上线**：`r2s deploy df917d1`、`split.sh data` / `gateway 4b97377`）；「最近任务」第一节）。
- **服务器**：平台在 `5090-2`；仿真和采集 11-04 起 `5090-1` … `5090-6` 都能用（`AGENTS.md`「GPU Servers for Simulation」：每卡按空闲显存最多 4 路，大批输出放 `5090-6`，`5090-1/2/5` 的 `/data` 快满）。
  - 每张卡最多 4 个仿真进程（每个约 6.6 GB，倒豆子 Plus 刚体豆子 11-04 实测 6.3–6.4 GB；8 个会撑满 32 GB 卡死）；单进程时 GPU 大部分时间空等 CPU，4 个进程单卡吞吐约 3 倍（11-02，「最近任务」第一节）。
### 倒豆子 Plus：任务、杯子池、专家、五维泛化布局（2026-11-03 晚 – 11-04，`chongzheng/task-pour-beans-plus`，进行中）

- **11-04 夜 – 11-05 现状（可行性过滤、杯子划分、开采）**：
  - 可行性过滤 335 个回合（`batch/feas_train_office` 在 `5090-2`，`feas_train_shenzhen`、`feas_probe` 在 `5090-4`；专家 `03d875d`）：任务成功 226，严格合格 98（29%）。`5090-4` 上 85 个布局复位就被判不稳、`run_batch` 无限重排了两个多小时：那台机器没有 `/data/robodojo-assets/sources`，SimReady / GenieSim 杯子是断链空壳。已从 `5090-2` 拷了要用的 41 个源目录（约 600 MB），补跑后全部完成。**多机部署前先 `find Assets -xtype l` 查断链。**
  - `run_batch.py`：分片退出 0 但一条都没记下（评测端跳过复位不稳的布局）时，跳过它的第一个布局，记进 `status.json` 的 `skipped`，`--resume` 保留。
  - 只差几粒的回合（57 个，杯外 287 颗）逐颗追踪：74% 是从 A 的杯壁 / 杯底穿出去的（2.5 mm 薄壁，一帧穿过），16% 是进了 B 又从 B 的杯壁 / 杯底穿出，只有 9% 真从 A 的杯口洒出。所以不是专家瞄偏：把杯口伸进 B 1.8 cm、降到 2.5 cm 的 A/B（41 个布局）合格 13 → 11、碰杯 3 → 5，已撤回；倒到最大角卡住时沿倾倒方向抖 ±8 mm（最多 3 次，`PLUS_SHAKE*`）把源杯残留从每回合 1.6 颗降到 0.7 颗，保留。
  - 用户选**剔除漏豆的杯子**而不是改物理（豆子接触偏移 1 mm、没开 CCD；之后要提高合格率可再试 CCD / 接触偏移 / 杯子 SDF 碰撞）。`real2sim/tasks/g1d_pour_beans_plus/feasibility.json`：每次出场平均穿壁 ≥ 2 颗的 28 件、从没成功过的 4 件（重叠 2 件）、可行性批次里没出场过的 28 件（探针没有夹得住的缩放）都剔除，孪生杯 `plastic_cup/00000`（1.35 颗 / 次）保留；可用 67 件，`cup_pool.py split --feasible` → 训练 54、评测 13（整族 `wave_curve_cup`、`simready_glass`）。布局里 `Rigid` 段 `type: cluttered` 的杯子 id 在 `Clutter/` 下（`metal_cup/00000` 是 Clutter 那件，Rigid 那件是无底杯）。剔除后孪生杯同族在原尺寸下只剩孪生杯夹得住，布局物体 L1 改成「孪生杯 + 另一件原尺寸训练杯」。本机 `check.sh` 219 passed。
  - **采集 1000 条（11-05 00:25 起）**：训练布局 `pour_beans_plus_layouts.py train --seed 1200 --count 4000`（办公室 2049、深圳 1951，只用 54 件训练杯，已核对），切成每台机器一份候选：办公室 1201 → `5090-4` `batch/plus_office_a`（24 路），1202 → `5090-3` `plus_office_b`（12 路）；深圳 1203 → `5090-1` `plus_sz_a`（20 路），1204 → `5090-6` `plus_sz_b`（9 路）。各机 `/data/robodojo-runs/beans-plus-20261103/repo_i`（`6733fe1`，资产解引用拷贝、只带布局用到的 25 种材质，`/data/robodojo-assets/sources` 也拷了），`bp_ship.py` 把合格 hdf5 搬到 `5090-2` 同名目录、不合格的只留特权 npz。坑：`5090-3` 的 `/root/.cache/ov` 是指向不存在目录的软链（别人的），要 `XDG_CACHE_HOME=$R/cache`；`5090-1` 开局有 11 个分片 Python GC 段错误（那台的 conda 环境），之后没再出现。首批合格率约 47%。
  - `export.py` 可以给多个 `--run`（不同主机 / 场景），按 env 配置分目录交给转换器；`g1d_train_dlc.py`：G1-D OpenWAM（`g1d_self` 读取器、`sim16` 转 EEF20、中期训练 step20000 起、lr 1e-4、全局 batch 256）的 DLC 提交，代码副本 `/mnt/data/chongzheng/openwam_g1/code/owam_g1dsim`（来自 `5090-2:/data/robodojo-runs/openwam-eval-20261020/owam_g1dsim`）。
- **11-05 上午现状（采完、导出中、DLC 链路已通）**：
  - 采集结束（09:13 放 `STOP`，09:45 手动收尾）：合格 1054（`plus_office_a` 431 / 898 回合、`plus_office_b` 264 / 581、`plus_sz_a` 231 / 542、`plus_sz_b` 128 / 293）。**`STOP` 只在布局之间检查，刚起的 worker 照样开跑第一个布局**，所以批次停不下来，收尾用 `bp_finish.py`（按 `status.json` 杀进程组、置 `done`）。`5090-1` 根分区 100% 满（别人的），worker 启动卡死 / 段错误，改 `XDG_CACHE_HOME`、`TMPDIR` 到 `/data` 后 `--resume` 正常；巡检把日志 30 分钟不动的 worker 杀掉。
  - `5090-2` 的 `/data` 被别人下载占到只剩 ~30 GB，汇总改到 `dsw-1` 本地盘 `/root/beans-plus/`（容器层，实例重建会丢）：`bp_pull.sh` 经 `/mnt/workspace/wanghao/ssh_config`（`5090_3414N` = `5090-N`）从 `5090-2` 和各采集机拉 json / npz / 日志和合格 hdf5（约 10 MB/s，1054 个 hdf5 共 173 GB）；`bp_ship.py` 在目标盘 < 70 GB 时不再搬。原始 hdf5 仍在各采集机和 `5090-2` 的 `batch/<名>`。NAS（`/mnt/workspace`）和 ossfs 写小文件都很慢，导出环境 `robodojo-lerobot` 拷到 `dsw-1:/root/miniconda3/envs/`（中途两份 tar 并写写坏过一个 `.so`，rsync 补齐），代码 `/root/beans-plus/code`（`repo_x` = `462c026` + XPolicyLab `scripts`、`utils`）。
  - 导出 `g1d_pour_beans_plus_1000`（`--run` 顺序深圳 a、b，办公室 a、b：深圳 359 全取、办公室 641）在 `dsw-1` 跑，约 14 s / 回合（14 核，转换器单进程），日志 `/root/beans-plus/export.log`，输出 `/root/beans-plus/lerobot/`。之后 `audit.py`、ModelScope 私有仓、OSS tar、registry、平台。
  - 平台：`real2sim/collections/g1d_pour_beans_plus-r1/round.json` 已 `r2s publish`（`5090-2` 运行目录 `real2sim/collections/`），导出后补 `result.json`。数据集（`simdataset`）的 `parts` 要在已部署版本的 `registry.json` 里，合并并 `r2s deploy` 后才能建。
  - ModelScope：`5090-2` 上保存的登录现在是 `liujzh`（不是之前发布用的 `ChongZheng`），没用；从 `dsw-1:/root/ms-venv`（modelscope 1.40.2，用户 11-05 登录为 `ChongZheng`）上传。
  - DLC：`dsw-share1` 禁止 CreateJob（共享 DSW 的拦截，只放行 keepwarm），从 `dsw-1` 提交。优先级 1 的两个 8 卡试跑排了 7 个多小时没调度；工作空间里别人多用 9，`--priority`（默认 9）和 `--gpus-per-node` 加进 `g1d_train_dlc.py` / `rsi_train.dlc_job`。1 × 4 卡、优先级 9 的试跑 `dlct1p6obso62b9k` 30 秒内调度并成功：拉数据 + 转 EEF20 39 s，60 步 1.1–1.5 s / 步（每卡 batch 2），loss 0.132，权重回写 `/mnt/data/chongzheng/openwam_g1/dlc/plus_pilot4-20261105T092455/out/`。数据集现在给 `.tar`（ossfs 写单个大文件约 14 MB/s，写展开目录慢得多），pod 里解到本地盘。OpenWAM 副本 `owam_g1dsim` 的 `G1DSelfDataset` 只认头部相机 `cam_left_high` / `cam_head`，XPolicyLab 转换器导出的是 `cam_high`：副本里改成两个仿真名都认（原文件存为 `g1_dex1.py.orig-20261105`），第一次试跑 `dlc1ty4dfvs5rk4l` 就是因此「empty head-video decode」失败。
- **11-05 下午现状（数据集发布到 OSS、32 卡训练已提交）**：
  - 导出 13:55 完成：1000 回合 / 646001 帧 / 878 种指令（办公室 641：种子文件夹 1210–1224；深圳 359：1230–1236、1240–1244），读回校验通过。`audit.py` 1000/1000 重新判定合格、布局互不重复（`final_validation.json` `validated`）。第一遍停在 `plus_office_a/seed1215/episode_000040`：放回高度差 1.003 cm > 1 cm，因为 sidecar 的 `start_z` 舍入到 0.1 mm、在线判定用精确值；插件审计阈值放宽 0.05 mm，之后的 sidecar 存到 µm。没做开环回放抽查。
  - OSS：`/mnt/data/chongzheng/openwam_g1/data/g1d_pour_beans_plus_1000.tar`（35206410240 字节，含审计文件，写入和从 OSS 读回的 sha256 都是 `7cea9694…`）；`dsw-1` 的 AccessKey 直连 OSS bucket 403，只能经 ossfs 挂载写。registry 已登记，`real2sim/collections/g1d_pour_beans_plus-r1/result.json` 已 `r2s publish`。
  - ModelScope（11-05 15:0x–15:2x）：`dsw-1` 上 `upload.py check / upload / verify`，私有数据集 `ChongZheng/g1d_pour_beans_plus_1000`（API 读回 `visibility=PRIVATE`），一次提交 revision `326016a7440a5d77b594f95b3871e36a5b201ee1`，188 个文件（181 个 LFS），约 6 分钟；verify 188/188 大小和 sha256 一致。上传日志 `dsw-1:/root/beans-plus/ms_upload.log`。`dsw-1` 代码副本的旧 `upload.py` 存为 `upload.py.bak-20261105`。
  - 平台：`r2s deploy 0abd2df` 后 `/api/info` 的采集数据里有 `g1d_pour_beans_plus_1000`（1000 条），现有 6 个平台数据集都没收它；要上平台「数据集」页，由仿真平台管理员新建（如 `beans_plus@v1`）或把它加进 `beans@v1` 草稿。
  - 训练：`dlcvwcutnj0vpk7o`（4 × 8 卡、每卡 batch 8、全局 256、6000 步、每 1000 步存、优先级 9），作业目录 `/mnt/data/chongzheng/openwam_g1/dlc/g1d_pour_beans_plus_1000-20261105T142800/`（`train-rank<N>.log` 每 5 分钟刷新，权重在 `out/`）。
  - 剩余：平台数据集（`simdataset`）由管理员建；撤销 `5090-2:/root/.r2s_beansplus.key` 对应的写 key；`dsw-1:/root/beans-plus/` 是容器层，正本以 OSS tar 为准。
- **11-04 现状**：豆子改成刚体（`granular`，每颗一个凸包，`pack_fill` 装杯，`g1d_beans_rigid_collect` 等 3 个 env 配置，物理 1/600 s、控制 30 Hz、Fabric），专家改成按杯和特权信息动态调节（下面「专家 11-04」）。`5090-2:/data/robodojo-runs/beans-plus-20261103/` 里 `repo_g` 是当前代码，`run_g.sh NAME GPU SEED IDS` 起单回合，`out/{e,f,g}*` 是最后三轮的回合；旧探针、A/B 两组和中间版本 11-04 已删。
- **专家 11-04**（`scripted_demo.py`，`profiles` 模式；A/B/C… 是 11-04 的单回合对照轮次，见常量注释）：
  - 倾角从杯腔算（`plus_tilt`：90° − 1.5 cm 弦上的最小外张角 + atan 0.3 + 8°，限 100–135°）；指根下倾 25°（高杯 20°），30° 时满杯在手里滑、掉杯；滚转到所需值 + 30°、最多 170°（负载下实际倾角比公式少 10–25°，留 10° 时 980-4 停在 94° 倒不完）。
  - 豆流阈值按目标杯口能接的豆子数（口径 / 豆子等效直径）缩放；倾角过 95° 后滚转减半；预倾在最高那颗豆子离杯沿 ≤ 1 cm 或出豆时转慢速。
  - 特权洒落反馈：豆子出了两杯、低于目标杯沿 1 cm、在杯口外，就回转 2°、停 15 步、杯沿间隙降 3 mm、瞄点按落点前后挪；倾角 < 30° 时掉出的是抓取 / 抬杯漏的，不参与。
  - 放回时源杯先竖直抬 4 cm 再平移（杯子在手里转了 15° 时撞倒过满的目标杯）。
  - 结果（12 个布局，各 1 次）：10 个倒成功、至少 4 个严格合格；B 组（旧专家）同 8 个旧布局 2 个。失败：980-7 目标高杯 `tumbler/00004` 倒前从手里滑掉（2/2），981-10 满杯高纸杯一次滑出 64 颗。成功但不合格的多是洒 2–9 颗。
- **无底杯**：`Rigid/metal_cup/00000` 杯腔底比杯底只高 0.1 mm，站着能装，抬起来豆子留在桌上（981-3、981-4）；`cup_pool.FLOOR_MIN` 0.5 mm 把它标成不能加载（126 件）。0.8–1.4 mm 的 4 件没测，留给可行性过滤。装豆检查从不抬杯，测不出这类问题。

- **用户要求**：把「能站稳、能装」的杯子（上一节 128 件里去掉站不稳的）做成倒豆子 Plus 的任务、数据集和测试基准；20% 杯子只评测不采集；任务和基准都做 5 个维度（空间 / 场景视觉 / 物体 / 视角 / 语言）的泛化，物体名称随机用；指令「把 A 中的豆子全部倒到 B 中」（豆子种类之后指定，现在是红豆）。追问后定下：双手各拿一只杯子空中对倒，再把两杯都平稳放回桌面；29 件 SimReady 杯子做 `object.usd` + metadata 适配后入资产库；划分 = 每族按件分层 + 整族保留（`wave_curve_cup`、`simready_glass`）；数据集 1000 条合格回合。
- **代码**：
  - 杯子：`scripts/objects/cup_profile.py`（杯腔高度图 → 轴对称轮廓、容积、杯腔判定 `in_cavity`、两杯外壁接触 `touching`）；`scripts/objects/cup_pool.py`（`real2sim/tasks/g1d_pour_beans_plus/cups.json`：127 件，每件轮廓、容积、3 个名称、能否直接加载；`split` 写训练 102 / 评测 25，`--feasible` 按探针结果重划）。`loads`：有 physics 或不是未适配的 SimReady；SimReady 适配后 127 件都能直接加载。
  - 任务 `g1d_pour_beans_plus`（`task/RoboDojo/{tasks,config}/`、`real2sim/tasks/g1d_pour_beans_plus/{definition,instructions}.json`，指令模板 `<source_cup>` / `<target_cup>` / `<beans>`，留 4 条中英模板只给 L3）；env 改动：流体 `spawn.points`、布局 `Camera` 外参偏移、`Imaging` 图像扰动（`env/observation_manager/imaging.py`）、`LAYOUT_METADATA`、按杯腔轮廓判豆子 `is_fluid_in_cup_profile`。
  - 专家 `scripted_demo.plus_actions`：`cup_to_cup_actions(profiles=…)` 按每只杯子的轮廓算夹持高度、下倾角、抬升、杯腔；倒满后两杯放回原处。采集插件 `scripts/datagen/plugins/g1d_pour_beans_plus.py`，验收 `plus_v1`：结尾 30 帧全部豆子在 B、两杯直立（≤ 15°）且回到桌面（z 差 ≤ 1 cm）；整回合两杯外壁间距 ≥ 1 mm；干扰物水平位移 ≤ 2 cm。
  - 布局 `scripts/datagen/pour_beans_plus_layouts.py`（`train` / `bench` / `probe`）：五维各 L0–L3，训练只用 L0–L2（比例 0.1/0.3/0.6），L3 只进基准（场景 `g1d_lab`、留出的材质 / 干扰物类别 / 指令模板 / 杯子）；基准 G0 25、G1–G3 各 50、每维每档诊断 10，共 325。
- **GPU 调试**（`5090-2:/data/robodojo-runs/beans-plus-20261103/`，`var/<变体>` 是改常量的临时副本，`variant.sh` 起单回合；注意 `collect.py` 用 `__file__.resolve()` 定根目录，副本里 `scripts/` 必须是真目录不是软链）：
  - 孪生塑料杯对倒（布局 971/0）原样沿用量杯参数（垫片在杯沿下 2 cm）时，源杯转到约 95° 源手压到目标手，两臂互推、杯子掉落；4 个变体对照：夹低（杯高 40%，2–6 cm）合格（546/546 颗、591 帧、无接触）、只抬高杯沿间隙也合格但 969 帧、两者都改漏 2 颗、下倾 20° 掉杯。采用夹低。
  - 新增倒豆闭环：流量超过每步 1.5% 往回转（一次倒出会从 B 口溅出，原来 39% 洒在外面），转到最大角后 60 步不再出豆就收（原来一直等到 1500 步上限）。
  - 修复：插件把 OmegaConf 的杯腔原样写 JSON 报错（`plain()`）。
- **探针结论（11-03 夜，`batch/probe2`、`probe3`，分析脚本在运行目录：`probe_phases.py` 按回合标 grasp / drop / place / spill，`fill_cal.py` 比豆子格点和沉降后的高度）**：probe2 2/18 合格、probe3 前 11 个 1/11。已改：
  - 杯腔轮廓加 `r_in`（每层最窄扇区）和喇叭口外壁修正；豆子格点按豆子高度范围内最窄半径排，开局不再有豆子在杯腔外。
  - 夹持按外壁坡度选高度（`plus_grip`：杯沿下 0.4 倍杯高附近、坡度 ≤ 10° 的地方），张口按滑入路径上最宽处（`plus_pad_width`，专家和布局 `fits()` 共用）；`GRIP_WIDTH` 上限 88 → 80 mm（垫片张口 95 mm，两侧各至少 7.5 mm；原来梨形马克杯滑入时被推走 2–3 cm）。
  - 豆量：`capacity()` 高估 2–3 倍，沉降后离杯沿 ≤ 20 mm 的回合抬杯时都洒（5 个回合）、≥ 26 mm 的都不洒；格点比沉降高 6–18 mm。现在 A、B 两杯的格点顶都要低于杯沿 `RIM_FREE` 25 mm。
  - 探针每件杯子用最接近 1 的、夹得住的缩放（0.85–1.15）；夹不住的不进探针（现在 90 件，加上 SimReady 是 114 件）。
  - 还没解决的主因：合爪后竖直抬杯时（第 140–165 帧）手臂猛甩、杯子被甩飞（probe3 262 次抬杯里 44 次）。逐帧跟踪（`var/trace*`，`trace_demo.py`）：目标平滑上升，手越落越远（到 3 cm），然后手和杯子朝相反方向弹开；关节力矩 ≤ 3 Nm 没饱和，手臂没碰桌面；失败回合的 IK 雅可比最小奇异值在抓取时是 0（成功回合 0.034），抓取时腕滚转 |q| < 0.05 rad 的大多掉杯、> 0.06 的几乎都不掉。试过都无效（各 4–12 个基线掉杯的布局，0 合格）：每步关节增量限 0.1 rad（`ikclip`）、合爪只挤进杯壁约 5 mm（`squeeze`）、IK 零空间把腕滚转拉到 ±0.12 rad（`roll_*`，已撤回）、倒回速度减半（`slowret`）。下一步该看奇异方向是哪一维、换抓取朝向（`turn` / 下倾角）或换解法，而不是再调 IK 增益。
  - 放杯倒下（`placeA` 约 86°）：倒完往回转时杯子在指垫间转了约 50°，放下时是斜的。
- **SimReady**：子代理做完 29 件的 `object.usd` 外壳和 metadata（`scripts/objects/simready.py`、`test_simready.py`；`5090-2:/data/robodojo-runs/simready-cups-20261103/`，`check_object` 10 s 29/29、装豆 29/29，质量按材料体积 × 密度截到材质区间）；`check_object` / `render_preview` / `render_lights` 没有 `object.usdz` 时读 `object.usd`，`run_batch` 的资产哈希收 `object.usd`。`cups.json` 按新检查结果重建：127 件全部能加载，划分不变（训练 102 / 评测 25）。**11-04 07:44 已提交资产库** `20261104-074429-789bc1`（58 个文件：29 新增 `object.usd`、29 替换 `metadata.json`；用户给的读写 key，放在 `5090-2:/root/.r2s_beansplus.key`，600；这个 key 在聊天里出现过，用户应在用完后撤销），等「资产 · 资产入库」审核，通过后 `ssh 5090-2 r2s sync-assets`。探针运行目录的 `repo/Assets/Object` 现在指向它的覆盖目录。
- **验证**：11-04 本机 `bash scripts/check.sh`（ruff 0.11.7 venv）219 passed、5 skipped；GPU 只有上述单回合，每个布局各 1 次。
- **下一步**：多机部署（`AGENTS.md`「GPU Servers for Simulation」），训练池和评测池布局各跑一遍可行性过滤，按失败原因统计后 `cup_pool.py split --feasible`、生成训练 / 基准布局、基准过滤、采 1000 条合格回合（按现在的合格率约要 2500–3000 个回合）、导出 / 审计 / 上传 / 登记。豆子包资产库提交 `20261104-100704-ecd304` 待审核，通过后 `r2s sync-assets`。PR 叠在 [PR #167](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/167) 上。下面 11-03 的「GPU 调试」「探针结论」是 PBD 豆子和旧专家的记录，抬杯甩飞在 11-04 刚体豆子的 40 多个回合里没再出现。

### 共享库杯子装豆检查：138 件 128 件能装（2026-11-03，`chongzheng/objects-cup-bean-hold`）

- **目的**：用户问倒豆能用多少个杯子（含 AgiBot GenieSim、NVIDIA SimReady），要把没验证过的都验一遍能不能装豆子。
- **新脚本** `scripts/objects/check_cup_holds_beans.py`（Isaac，`--device cpu`，PBD 仍在 GPU）：参数是 `Assets/Object` 下的物体目录，任意来源都行；SimReady 没有 `object.usd(z)`，加载目录里唯一的顶层 `.usd(a)`，刚体从几何子节点挪到根节点（`RigidObject` 的要求）。流程：杯子作为动态刚体先站 0.5 s，记倾角（`stands`）；然后固定住（kinematic，相当于目标杯拿在手里：动态时 20 g 的塑料杯会被 30 g 落下的豆子砸倒，结果每次都不一样）；从碰撞体打竖直射线得到高度图，从图边做 priority flood 算每格的溢出高度，低于溢出高度 1 cm 的格子是杯腔（凸分解碰撞块之间的接缝会漏射线，只有和图边连通的空格才算杯外）；把任务同款红豆（`RED_BEAN_PHYSICS`，约 200–250 颗）倒到杯腔最大内切圆的圆心，3 s 后数落在杯腔格子上方且低于溢出高度、或在内收杯沿下面的豆子，≥ 95% 算 `pass`。输出 `metrics.json`、每个杯子的 `cavity/<n>.npz`（高度图、溢出高度、杯腔，相对杯子根节点）和俯视图。
- **结果**（`real2sim/objects/cup_beans_check.json`；运行目录 `5090-2:/data/robodojo-runs/cup-beans-20261103/`，`all/` 和 `all_b/` 是两张卡上各跑一遍，138 件通过与否和数字完全一致）：
  - Real2Sim 自建 60/60。
  - RoboDojo 官方 26/27：`Clutter/cup/00000`（Togepi 造型杯）94.7%，左侧有少量豆子跑到杯外，刚好低于阈值。
  - GenieSim 12/18：9 个 `benchmark_beer_mug` 都把杯里的啤酒建成了实体，杯腔只剩上面 11–68 mm（杯高 17–26 cm），5 个判不过，4 个过了也只能装一点；`iros_trash_iros_paper_cup` 是揉皱的纸杯（开口 10 mm）。`benchmark_cup` 5 个、`genie_markcup`、`genie_papercup`、`iros_pen_cup` 都能装。
  - SimReady 30/33：`dishware_mug_a01` 的碰撞体没写近似方式，运行时整个杯口封死；`kitchenware_cup_d01` 的 SDF 碰撞体只有杯底、没有杯壁（射线全打在 1 mm 高处），豆子从杯壁穿出去；`dishware_cup_paper_stacked_a01` 是一摞纸杯。`kitchenware_mug_d01` 是圆底，自己放着斜 22°（138 件里唯一站不稳的），但能装。
- **仍要注意**：SimReady 杯子任务加载器读不到（`layout_manager` 只认 `object.usdz` / `object.usd`），要用在任务里得先转成 `object.usd(z)`（刚体放根节点、补 `metadata.json` 的 `physics.size`/质量）；GenieSim 和 SimReady 的质量 / 摩擦是源模型参数或缺省（脚本里缺省 0.2 kg）。这次只验了「固定住能装、不漏」，没验抓取、倒出和动态下的稳定性。
- **验证**：上面两遍全量 GPU 运行（GPU 7、GPU 3，各约 2 分钟）；早期版本的判据问题（按网格顶点找杯口、按圆口半径算、接缝漏射线、杯沿下的豆子、动态杯被砸倒）都在单独的小批量里对照截图改过。本机 `bash scripts/check.sh`（uv 临时环境、ruff 0.11.7）201 passed、4 skipped。
- **下一步入口**：`scripts/objects/check_cup_holds_beans.py --out <dir> <物体目录...>`；`cavity/<n>.npz` 就是专家脚本要的每杯杯腔数据（杯口高度、开口、容积），可以从这里接成按杯子的倒豆参数。
