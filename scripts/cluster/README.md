# 5090 Slurm 试点集群（类 PAI-DLC）

5090-10～14（华为云 ECS `ecs-5090-cb2-0035-0001..0005`）和 5090-7/8/9（`ecs-5090-40-0005/0003/0004`，原 rtx5090-138/162/180，11-11 清空后加入）共 8 台，各 8×RTX 5090 / 264 线程 / 1.5 TB，Ubuntu 22.04，驱动 580，内网 192.168.0.0/24）组成的 Slurm 26.05.5 集群（5090-15 即 `0006` 11-09 移出，只保留账号和 `/obs` 挂载）。agent 在 DSW、本机或任何能访问面板的地方，用自己的 Slurm JWT 提交、查看、取消作业，体验对齐 `scripts/datagen/g1d_train_dlc.py` 的 DLC 流程。

```
DSW / 本机 agent ── slurm.py ──┐
浏览器 /slurm 页面 ────────────┤  http://123.56.183.38:10100/slurm/api  （面板 dsw_gpu_panel，阿里云）
                               ▼
              slurm-tunnel.service（SSH 转发，仅 permitopen 192.168.0.24:6821）
                               ▼
5090-10  robodojo-slurm-gateway :6821 ── slurmrestd 127.0.0.1:6820 (JWT) ── slurmctld / slurmdbd(MariaDB)
                               ▼
5090-7..14   slurmd + /usr/local/bin/robodojo-job（cgroup v1 隔离 CPU/内存/GPU）
             统一卡池 64 卡：分区 gpu（批量，qos normal 每人同时 32 卡、最多 50 个任务）和 debug（rdev，每人 4 卡，QOS 优先）都含全部 8 台；
             5090-10 Weight=100（批量最后才用）、Features=login（rdev --prefer）、CoreSpecCount=8 给登录用户留 16 线程
             /scratch = 本机 2 TB 数据盘（作业目录 + OBS 缓存）   /shared = 5090-10 NFS（日志、代码包、家目录）
             /obs/Public、/obs/Employee = OBS 挂载（rclone，块缓存在 /scratch/rclone-cache，rjob 组可读写）
```

## 登录机（类 DSW）：5090-10

每人一个 Linux 账号（管理员 `PUBKEY=<公钥文件> add_user.sh <姓名>`），`ssh -p 34152 <姓名>@116.63.180.90` 登录，家目录 `/shared/home/<姓名>` 在 NFS 上，训练节点上的作业看到同一份文件。不用 token：

```bash
rdev 2 8                          # 2 张卡、8 小时的 shell，优先 5090-10（每人最多 4 卡、单次 24 h，超限立即拒绝）
rdev 1 4 jupyter lab --no-browser --port 8888 --ip 0.0.0.0   # 本机 ssh -p 34152 -L 8888:<节点 IP>:8888 <姓名>@116.63.180.90
sbatch -p gpu --gres=gpu:4 train.sbatch           # 原生 Slurm，直接排队到训练池
rjob submit --gpus 4 --input ... --output ... -- python train.py   # 同 slurm.py（OBS 输入输出、代码打包），自动签 token
```

- 登录会话（`user-<uid>.slice`）看不到 GPU，限 8 核 / 64 GB；GPU 只从 `rdev` 或作业拿，避免绕过排队直接占卡。
- 运行环境：节点系统 Python 3.10 加自己的 venv（`node_setup.sh` 装了 `python3-venv`/`python3-dev`/`cmake` 和 EGL、OSMesa、Vulkan 的库），或者家目录里的 Miniforge，或者容器镜像：`rjob submit --image`、`rdev --image IMAGE ...`、sbatch 里 `srun rimg exec IMAGE cmd`。节点没有 CUDA 工具链，`deploy.sh tools` 从 `pytorch:2.8.0-cuda12.8-cudnn9-devel` 拷一份到 `/shared/opt/cuda-12.8`（6.6 GB）供编译 CUDA 扩展。
- 没要 GPU 又没写 `--mem` 的作业原来按 `DefMemPerNode=UNLIMITED` 申请整台机器的内存（`DefMemPerGPU` 只管要 GPU 的作业，又不能和 `DefMemPerCPU` 同时设），要等一台完全空的节点，跑起来后那台的 8 张卡谁也用不了；`conf/job_submit.lua`（`JobSubmitPlugins=lua`）给它们补 `--mem-per-cpu=5333`（与 GPU 作业 160000 MB / 30 线程同比例）。
- 云镜像把主机名映射到 `127.0.1.1`（cloud-init `manage_etc_hosts` 开机重写），节点解析自己成回环地址，多机 torchrun c10d 汇合时把 `localhost` 发给其他节点而卡死；`deploy.sh config` 的 `install_hosts` 删掉这行并关掉 cloud-init 的改写。

## 容器镜像（Apptainer）

集群节点装 Apptainer 1.5.5（PPA 包，非 setuid，用户命名空间 + squashfuse），`node/rimg` 装到 `/usr/local/bin/rimg`，`robodojo-job` 的作业规格多一个 `image`（网关校验格式，`slurm.py --image`）。

- 镜像写 Docker 引用或 `.sif` 路径。Docker Hub（节点直连不通）走 5090-10 的内网镜像源 `192.168.0.24:5000`：Ubuntu 的 `docker-registry` 2.8 做 DaoCloud 镜像站的 pull-through 缓存（`deploy/conf/registry.yml`，数据在 `/scratch/registry`，只监听内网、不能 push）。节点公网只有约 2 MB/s（11-09 测 DaoCloud、dockerproxy、download.pytorch.org 都是 ~2 MB/s），所以 `rimg` 先向内网镜像源要标签的 digest，再按 digest 从华为云 SWR 上的社区镜像 `swr.cn-north-4.myhuaweicloud.com/ddn-k8s/docker.io/...` 拉（同一 4.18 GB 层实测 33.6 MB/s；按 digest 拉，内容不会和 Docker Hub 不同），没有的再走内网镜像源。`nvcr.io`、`ghcr.io`、`quay.io`、`registry.cn-beijing.aliyuncs.com` 节点能直连，直接拉。
- 转换后的 SIF 放 `/shared/images/cache/`（NFS，`root:rjob` 3775：大家都能加，只有所有者能替换），按引用字符串命名，同一镜像全集群只转换一次（`flock` 互斥，NFSv4 上要以写方式打开锁文件）；各节点再拷到本地 `/scratch/images/` 运行。`rimg exec` = `apptainer exec --nv --pwd $PWD -B /shared,/scratch,/obs`，家目录和环境变量照常带进去，GPU 只有 Slurm 分到的卡。
- 实测（11-09，demo）：`pytorch/pytorch:2.7.1-cuda12.8-cudnn9-runtime`（SIF 3.9 GB）两个作业同时提交到 5090-13 和 5090-10，一个从 SWR 转换（约 9 分钟），另一个等锁后直接拷贝，都打印 `2.7.1+cu128 True NVIDIA GeForce RTX 5090`；之后 `sbatch` + `srun rimg exec` 6 s、`rdev --image` 4 s 跑完；SWR 没有的镜像（`curlimages/curl:8.11.1`）自动回退到内网镜像源。
- PyTorch 2.7.1（镜像和 wheel）自带 NCCL 2.26.2+cuda12.2，在这批机器上（卡间 P2P 不支持，走 SHM / socket）all-reduce 必报 `illegal memory access`（内核 Xid 13/43），各种 `NCCL_*_DISABLE` 都不行；NCCL 2.27.5（torch 2.8/2.9 镜像）、2.27.7、2.28.9 正常，所以文档推荐 2.8.0/2.9.1 镜像。
- `apptainer --nv` 绑定 `/usr/share/vulkan/icd.d/nvidia_icd.json` 和 `implicit_layer.d/nvidia_layers.json`，这里的驱动把它们装在 `/etc/vulkan/`，容器里看不到 NVIDIA 的 Vulkan 驱动（SAPIEN 报找不到设备）；`deploy.sh images` 在 `apptainer.conf` 里加 `bind path = /etc/vulkan/...`，原路径绑进每个容器。不要在 `/usr/share/vulkan` 再放一份（11-10 先用软链，宿主和容器里每张卡都被列两次，`vulkaninfo` 8 卡变 16 张；Isaac Sim 的多卡渲染随后段错误，或一帧都不出，倒豆子 smoke 作业 223/226/228）。PyTorch 官方镜像缺 `libEGL`/`libglib`/Vulkan loader，仿真渲染用 `/shared/images/common/sim-base-v1.sif`（`conf/sim-base.def`：2.9.1 runtime + 渲染库，apt 走华为云源，构建约 2.5 分钟）。
- 实测（11-10，demo，详见 HANDOFF）：多机 sbatch 和 rjob 的 torchrun（2×8 卡）、LIBERO（MuJoCo EGL，宿主 venv 和 sim-base 容器，GL_RENDERER 为 RTX 5090）、RoboTwin（SAPIEN Vulkan + cuRobo，宿主 venv 采集 2 条，容器渲染自检）、OpenWAM 策略服务（作业里起，登录机和本机经端口转发连上）、作业数组、纯 CPU 作业、`rdev` 的终端 / 无终端 / Jupyter、Miniforge、`rjob --code --input --output --image`。
- Isaac Sim（11-10）：`node/robodojo-sim` 装到 `/usr/local/bin/robodojo-sim`，是 chongzheng 的 `bp-r1/sim.sh` 的通用版：镜像改为公共的 `/shared/images/common/robodojo-isaac-v2.sif`，资产库副本（41 GB，从 5090-2 `/data/robodojo-assets` 拷来）和 Kit 扩展挪到 `/shared/opt/robodojo/`（root 只读，不计限额），运行目录默认 `~/robodojo-runs/<run>`（原来固定在 `~/bp-r1/data/robodojo-runs`）。Slurm 下的几处坑（`XDG_RUNTIME_DIR`、Vulkan ICD 加载两次、nvliblist 缺 580 驱动的库、Kit 缓存和扩展）都在脚本里处理并注释。镜像定义在 `deploy/conf/isaac/`。
- 运维：`bash scripts/cluster/deploy/deploy.sh images`（装 Apptainer、内网镜像源、目录和工具，可重复执行）。清理由 `robodojo-storage`（每台每小时）负责：`/shared/images/cache` 30 天、`/scratch/images` 14 天没用就删，最近使用时间是 `rimg` 每次运行时刷新的 `.<镜像>.lock` 的 mtime（盘挂载为 `noatime`，访问时间不可用）。
- 存储限额（`node/robodojo-storage`，11-10）：5090-10 每小时 `du` 每人的 `/shared/home/<u>` 和 `/shared/images/<u>`（约 7 s），超过软限 100 GB 时提交会警告，超过 3 天、或超过硬限 200 GB 时拒绝提交（11-10 17:0x 从 300 GB / 7 天改成这样）。名单在 `/etc/slurm/storage_quota`（`<uid> block|warn <说明>`），`job_submit.lua` 用 `slurm.log_user` 显示原因（`sbatch` / `srun` 能看到）；网关从 `/shared/usage.json` 读：block 返回 403，warn 在提交结果里带 `warning`，`rjob` 打印出来。没用内核配额：ext4 开 quota/project 特性要卸载 `/scratch`，这块盘上同时有 NFS 导出、镜像源和作业；代价是超限的人在作业里还能继续写，最多写满一小时。`/shared/tmp/<u>` 3 天（11-10 从 7 天改）、`/scratch/tmp` 7 天没改动删除，改动取 mtime 和 ctime 的较晚者：11-10 干跑时只看 mtime 会删掉 5090-12 上 22 万个前一天刚解包的文件（tar、`cp -a`、rsync 保留源文件 mtime）。`/scratch/tmp` 还跳过在该节点有进程的用户（数据集解包后只读不写）。
- 原生 `sbatch`/`srun` 不经过网关的 OBS 输出路径检查（key 本来就删不了东西）。

## 用户（集群外：DSW、本机、agent）

```bash
export SLURM_JWT=<token>          # 或写入 ~/.config/robodojo/slurm_jwt
python scripts/cluster/slurm.py submit --name smoke --gpus 1 --wait -- nvidia-smi -L
python scripts/cluster/slurm.py submit --name train --gpus 4 --code . \
    --input data=obs://yw-2030-extern/Public/datasets/<name>/v1/ \
    --output obs://yw-2030-extern/Employee/<user>/runs/train-001/ --sync-every 600 \
    --image pytorch/pytorch:2.9.1-cuda12.8-cudnn9-runtime -- 'torchrun --nproc_per_node=4 train.py --data $RJOB_INPUT_DATA'
python scripts/cluster/slurm.py list --history | status <id> | logs <id> -f | cancel <id> | nodes
```

- 作业里有 `RANK`/`NODE_RANK`（节点序号）、`WORLD_SIZE`（节点数）、`NPROC_PER_NODE`、`MASTER_ADDR`、`MASTER_PORT`（同 DLC 的 PyTorchJob），`RJOB_INPUT_<NAME>`、`RJOB_OUTPUT_DIR`。命令是一个参数时在节点上当 bash 脚本运行（变量在节点上展开，所以要单引号）；多个参数逐个转义、不展开，`slurm.py` 见到 `$` 就拒绝提交（11-10 之前 `--node_rank=$RANK` 原样传进 torchrun）。
- slurmrestd 提交的作业批处理环境里没有 `SLURM_CPUS_PER_TASK`，`robodojo-job batch` 原来不带 `--cpus-per-task` 起步骤，任务只拿到 1 核 2 线程（双机 NCCL 0.67 GB/s，DDP 被数据加载拖死）；现在按 `SLURM_JOB_CPUS_PER_NODE` 给满。
- 用户第一次运行 obsutil 时（家目录按 passwd 取，没有 `~/.obsutilconfig`）它只在家目录写一个空模板，忽略 `-config` 并以 3 退出（「Please set ak, sk and endpoint」），所以每个新用户第一个带 `--input`/`--output` 的 rjob 都会失败；`robodojo-job` 见到这句就重试一次。
- 输入按来源字符串在每个节点缓存一次、后续作业复用，所以 OBS 路径要带版本；`refresh` 才重新下载。下载用 32 路并发（11-06 在 5090-12 实测：多文件约 4.7 GB/s，单个 2 GB 文件约 1 GB/s；obsutil 默认 5 路只有约 220 MB/s）。
- 不想整份下载时直接读写 `/obs/Public/...`、`/obs/Employee/...`。所有人共用一个 key：OBS 分不清谁删了什么，`rm` 在挂载里就是真删；`Public/` 只在 key 的 IAM 策略禁止删除时才挂成可写，`obs_setup.sh` 每次先探测（删一个不存在的键，403 AccessDenied 才可写，204 则 Public 只读）。写入先落本机缓存、关闭文件后上传；别人新上传的文件最多 5 分钟后可见。现用 key（IAM 用户 yw-2030Lab-extern）在整个桶都不能删除（11-06 实测 Employee/ 也 403），所以挂载里 `rm`、`mv`（复制后删原件，会留下两份）、先写临时文件再改名的工具（rsync、编辑器）都会报 I/O 错误；覆盖同名文件仍可以。实测（11-06，1.99 GB 单文件 / 1 GB 写入）：读 5090-13 0.81 GB/s、另 9 台 0.36 GB/s；`cp` 写入 0.4–0.8 GB/s，约 5–10 s 后在 OBS 可见。整份数据要快就用作业的 `--input`（32 路，约 4.7 GB/s）。另外 6 台 5090（5090-1～6）也挂同样两个目录，只给 root；盘上空闲 ≥40 GB 的开 20 GB 写缓存（至少留 10 GB），否则不缓存（只能顺序写，如 `cp`）。覆盖项在各机 `/etc/robodojo-cluster/obs-mount.env`、`obs-mount-<Public|Employee>.env`（`OBS_RW=--read-only`）。
- 输出只能写 `Employee/<user>/`；`Public/` 要 `--allow-public` 且目标前缀为空（只增不删），任何环节都不删 OBS 上的对象。上传并核对文件数后作业才 `COMPLETED`；上传失败作业失败、工作目录保留 3 天。
- 看板：<http://123.56.183.38:10100/slurm>（计算平台二级导航「Slurm 集群」），只读，类似 DLC 任务列表：运行中、排队中（分区内按优先级的位次和原因）、最近 3 天已结束的任务（资源、GPU 资源效率 = 运行期所占卡的平均利用率，面板每 30 s 采样）和节点 GPU 占用，不用登录也不能提交；和面板首页一样是 BanzhiFlywheel 平台的外观，可切日间 / 夜间 / 跟随系统。页面底部是提交说明，agent 用的 skill 是 `scripts/cluster/SKILL.md`（看板 `/slurm/skill.md` 可下载；5090-10 上在 `/shared/skills/robodojo-slurm/`，`add_user.sh` 给新账号链进 `~/.claude`、`~/.codex`、`~/.cursor` 的 skills 目录）。仿真数采的 skill 是 `scripts/cluster/DATAGEN_SKILL.md`（`robodojo-datagen-ops`，看板 `/slurm/datagen-skill.md`，5090-10 上在 `/shared/skills/robodojo-datagen-ops/`，同样链给每个账号）。
- PAI-DLC 看板：<http://123.56.183.38:10100/dlc>（计算平台二级导航「PAI-DLC」），PAI-DLC 工作空间 WS_EAI_2030（419331）的运行、排队（DLC 给的配额内位次）和最近 3 天创建的已结束任务，按提交人汇总 GPU；只读，顶部是 DLC 的「分布式训练指南」（「Slurm 集群」页顶部的同名指南讲 5090 集群）。面板机没有阿里云凭证：`dsw-1` 上 `/root/dlc-push/dlc_push.py`（`panel/dlc_push.py`，`setsid nohup`，日志 `push.log`；实例重建后重跑）每分钟用 DSW 实例角色查 `ListJobs --ShowOwn false`（不加只列实例主人的任务；`--Status` 一次只认一个状态，所以 Running/Queuing/EnvPreparing/Restarting 各查一次，再加最近 3 天创建的），只留白名单字段（不含命令、环境变量、数据源、镜像：任务环境变量里有明文 API key），带 `X-Push-Secret`（面板 `.dlc_push_secret`，dsw-1 `/root/dlc-push/secret`）POST 到 `/dlc/push`，存 `.dlc_jobs.json`；超过 5 分钟没更新页面会提示。DSW 实例角色没有 `pai:GetQuota`，所以不显示配额总量。「GPU 利用率」列来自云监控 `acs_pai_dlc` 的 `JOB_GPU_ACCELERATOR_DUTTY_UTIL` / `JOB_GPU_ACCELERATOR_MEMORY_UTIL`（`cms DescribeMetricLast`），需要给该角色加 `cms:DescribeMetricLast`（云监控只读）；没有权限时列里是「—」，表下有提示（`pai-dlc GetJobMetrics` 也被拒，连自己的任务都读不到）。

## 管理员（本机需有 `~/.ssh/config` 的 5090-7..15 和 Aliyun 别名）

日常运营（巡检、加用户、配额、排障、改动和验收流程）给 agent 的 skill：`OPS_SKILL.md`（`robodojo-slurm-ops`）。

| 操作 | 命令 |
| --- | --- |
| 编译 deb（一次） | `ssh 5090-13 'bash -s' < scripts/cluster/deploy/build_slurm.sh` |
| 部署 / 更新 | `bash scripts/cluster/deploy/deploy.sh`（只更新脚本：`... deploy.sh tools`） |
| 加用户并签发 token | `[PUBKEY=<公钥文件>] bash scripts/cluster/deploy/add_user.sh <name> [account] [days]`（带公钥才能登录 5090-10） |
| slurmd 开机起不来 | 重启后 slurmd 可能早于驱动建出 `/dev/nvidia*` 启动，报 `can't stat gres.conf file /dev/nvidia0` 退出（11-08 的 5090-11）；`deploy.sh config` 装 `conf/slurmd-gpu.conf` 到 `slurmd.service.d/`：先跑 `nvidia-smi -L`、失败 30 s 后自动重试 |
| 改分区 / QOS / 默认值 | 改 `conf/slurm.conf`（或 `conf/job_submit.lua`）后 `bash scripts/cluster/deploy/deploy.sh config`（`scontrol reconfigure` 重启 slurmctld，正在跑的作业不受影响）。`config` 和完整 `deploy.sh` 都会把 qos normal 的 `MaxTRESPerUser` 写成 `gres/gpu=32`，qos debug 写成 `gres/gpu=4`；`normal` 的 `MaxJobsPerUser=50` 由完整部署写入 |
| 配 OBS 凭证和 `/obs` 挂载 | `HUAWEI_OBS_AK=.. HUAWEI_OBS_SK=.. bash scripts/cluster/deploy/obs_setup.sh [endpoint] [host ...]`（默认 15 台；挂载服务 `robodojo-obs@Public` / `@Employee`） |
| SSH 只许密钥 | `bash scripts/cluster/deploy/deploy.sh ssh`（`conf/sshd-robodojo.conf` → `/etc/ssh/sshd_config.d/00-robodojo.conf`，排在 cloud-init 的 `50-` 前面才生效；关了密码登录，root 只能用密钥，紧急时用华为云控制台 VNC；训练节点（除 5090-10 外的 7 台）另加 `conf/sshd-train.conf` 的 `DenyGroups rjob`：家目录和公钥在 NFS 上，不加的话用户能直接 ssh 进训练节点绕过排队用全部 8 卡，用户只能登 5090-10，作业经 slurmd/srun 不受影响） |
| 节点上下线 | `ssh 5090-10 scontrol update nodename=ecs-5090-cb2-0035-000N state=resume`（或 `drain reason=...`） |
| 加节点 | 先把机器清干净（11-11 的 5090-7/8/9，记录在各机 `/var/log/robodojo-node-reset-20261111.log`）：停掉 Slurm 外的进程和服务（tmux、nohup 守护进程、supervisor、Cursor/Codex 服务端、docker、tailscale、自建 NFS 和网页服务），root 的 `authorized_keys` 换成和 5090-11 一样（否则持钥匙的人还能用 root 绕过排队），卸掉数据盘和 fstab 里的 NFS / bind 行后 `wipefs -a`（`node_setup.sh` 只格式化空盘；卸载后仍 busy 多半是挂到已停 NFS 服务端的 hard 挂载或系统服务的挂载命名空间，重启解决），删系统盘上的个人目录。再看 `/boot`：这批机器 488 MB 的 `/boot` 装 3 个内核就满，新内核 initrd 写不进去会让 dpkg 卡住、下次开机起不来；卸掉不用的旧内核，确认 GRUB 默认内核有 initrd 且 `dkms status` 里有它的 nvidia。然后把别名加进 `deploy.sh`、`add_user.sh`、`obs_setup.sh` 的 `NODES`，在新节点上按 5090-10 的 UID 建好已有用户（`rjob` 组 19999），跑 `deploy.sh` 和 `obs_setup.sh <新节点>` |
| 配额 | `sacctmgr modify qos normal set MaxTRESPerUser=gres/gpu=32`（仍 `MaxJobsPerUser=50`）；qos debug（rdev）：`MaxTRESPerUser=gres/gpu=4`。账户 `robodojo` |

面板侧文件（`panel/`）：`slurm_panel.py`、`templates/slurm.html`、`../SKILL.md`（改名 `slurm_skill.md`）以及两页共用的 `bzf.css`、`bzf.js` 放到 Aliyun `/root/dsw-management-panel/`；首页 `templates/index.html` 不在仓库里，用 `python3 restyle_index.py templates/index.html <加主题前的备份>` 换成同样的平台外观和产品栏（含 `/slurm` 入口，补丁前自动备份），`app.py` 在 `db = DatabaseManager()` 后注册 `slurm_bp`，管理密钥 `.slurm_admin_secret` 与 5090-10 `/etc/robodojo-cluster/gateway.env` 的 `ADMIN_SECRET` 相同；`slurm-tunnel.service` 放到 Aliyun systemd；`systemctl restart dsw_gpu_panel` 生效（模板有缓存）。

BanzhiFlywheel 平台（10081）的「计算平台」三页是同一份数据：网关在阿里云本机只读转发面板的 `/api/status`、`/slurm/overview`、`/dlc/overview`、两份 `skill.md`，并从 `slurm.html` / `dlc.html` 里取出 `<div class="guide">…</div></details>` 作为「分布式训练指南」（`BanzhiFlywheelWeb/SPLIT.md`）。改这几个接口的字段或指南块的结构时，要同步改 `BanzhiFlywheelWeb/index.html` 的计算平台页；`src/real2sim_platform/test_split.py` 用这两个模板检查指南还能取到。

测试：`python -m pytest -q scripts/cluster/test_cluster.py`（CPU）；集群端到端见 HANDOFF 2026-11-06 一节。
