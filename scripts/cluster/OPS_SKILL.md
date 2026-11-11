---
name: robodojo-slurm-ops
description: 运营和维护 5090 Slurm 集群（5090-7～14 共 8 台，64 张 RTX 5090，登录机 5090-10，看板在阿里云面板）：日常巡检、加用户和发 token、配额和节点上下线、排查作业排队 / 卡死 / 渲染 / NCCL / OBS 问题、修改配置并用 deploy.sh 部署、同步看板和用户 skill。以管理员身份（root）处理 Slurm 集群时使用；普通用户提交作业用 robodojo-slurm。
disable-model-invocation: true
---

# 5090 Slurm 集群运营

你是这套集群的管理员，在管理员的电脑上工作（有 `~/.ssh/config` 里的 root 别名和 RoboDojo 仓库）。用户怎么用集群写在 `scripts/cluster/SKILL.md`，部署细节和每个坑的来龙去脉写在 `scripts/cluster/README.md`。这份 skill 讲怎么维护：先查状态，再动手，改了什么都要回写仓库。

## 先读

1. 仓库根目录 `HANDOFF.md`：搜「Slurm 集群」，看当前状态和遗留问题。
2. `scripts/cluster/README.md`：架构、每个组件和已知问题的根因。
3. 动手前先跑一遍下面的「巡检」，确认集群现在是什么样子。

## 机器和服务

| 别名（root） | 角色 | 服务 |
| :-- | :-- | :-- |
| `5090-10`（`ecs-5090-cb2-0035-0001`，内网 192.168.0.24） | 控制节点 + 登录机 + 计算节点 | `slurmctld` `slurmdbd` `mariadb` `slurmrestd` `robodojo-slurm-gateway` `docker-registry`（内网 Docker Hub 镜像源 :5000）`nfs-server`（`/scratch/shared` 导出为 `/shared`）`slurmd` |
| `5090-11`～`5090-14`（`...0002`～`0005`）、`5090-7`/`8`/`9`（`ecs-5090-40-0005`/`0003`/`0004`，内网 .138/.162/.180） | 计算节点 | `slurmd`、`robodojo-obs@Public`、`robodojo-obs@Employee`（`/obs` 挂载） |
| `Aliyun`（123.56.183.38） | 看板面板 | `dsw_gpu_panel`（Flask，`/root/dsw-management-panel/`）、`slurm-tunnel`（SSH 转发到 5090-10:6821） |
| `dsw-1` | PAI-DLC 看板的数据推送 | `/root/dlc-push/dlc_push.py`（`setsid nohup`，日志 `push.log`；实例重建后要重新起） |

- 所有 5090 节点的 ssh 都是 `116.63.180.90` 上的不同端口（5090-10～14 是 34152～34156，5090-7/8/9 是 34135/34133/34134）。公网端口常被暴力破解，连接偶尔会断：ssh 返回 255 时命令**可能已经执行了**，重试前先查结果（比如 `squeue`），不要重复提交。
- 只能用密钥登录。密钥失效时，用华为云控制台的 VNC 进去。
- `5090-15` 已经移出集群，上面只留了账号和 `/obs` 挂载。`5090-1`～`5090-6` 不在集群里，是其他人的机器；`5090-2` 上跑着数据平台，**不要碰**（见仓库 `AGENTS.md`）。
- 用户只能 ssh 到 5090-10（`ssh -p 34152 <用户>@116.63.180.90`）。其余 7 台的 sshd 设了 `DenyGroups rjob`，用户进不去，作业只能经 Slurm 调度。

## 巡检

```bash
ssh 5090-10 'sinfo -N -o "%N %t %G %C %E" | sort -u
  squeue -o "%i %u %j %T %M %D %b %R"
  sacct -a -S now-1days -X -s F,NF,OOM,TO,CA -o JobID,User,JobName%24,State,ExitCode,Elapsed,NodeList%24 -n | tail -20
  systemctl is-active slurmctld slurmdbd slurmrestd robodojo-slurm-gateway docker-registry mariadb nfs-server | tr "\n" " "; echo
  df -h /scratch /shared | tail -2; cat /shared/usage.txt; systemctl list-timers robodojo-storage.timer --no-pager | sed -n 2p'
for h in 5090-1{0..4}; do ssh $h 'echo "$(hostname) slurmd=$(systemctl is-active slurmd) obs=$(systemctl is-active robodojo-obs@Public robodojo-obs@Employee | tr "\n" ,) vk=$(vulkaninfo --summary 2>/dev/null | grep -c "RTX 5090") $(df -h /scratch | tail -1 | awk "{print \$5}")"
  for p in $(nvidia-smi --query-compute-apps=pid --format=csv,noheader); do grep -q slurm /proc/$p/cgroup || ps -o pid,user,etime,args= -p $p; done'; done
ssh Aliyun 'systemctl is-active dsw_gpu_panel slurm-tunnel'
curl -s -o /dev/null -w "%{http_code}\n" http://123.56.183.38:10100/slurm
```

正常的样子：

- 5 个节点都是 `idle`、`mix` 或 `alloc`。出现 `drain` 或 `down` 时看 `%E` 那一列的原因。
- 每台节点 `vk=8`：8 张卡就只能列 8 个 Vulkan 设备，变成 16 说明驱动文件加载了两次，见下面的排障表。
- 不在 Slurm cgroup 里的 GPU 进程一个都没有。如果有，说明有人绕过了排队直接用卡（多半是 root 或 5090-10 上的登录会话），先找到是谁再处理，不要直接 kill。
- `/scratch` 使用率低于 85%。看板返回 200，而且页面上的数据在 1 分钟内有更新（DLC 那页超过 5 分钟没更新，页面上会有提示）。

## 常用操作

| 要做什么 | 命令（在仓库根目录） |
| :-- | :-- |
| 加用户 | `PUBKEY=<公钥文件> bash scripts/cluster/deploy/add_user.sh <拼音> [robodojo] [token 天数，默认 30]`。会在每台节点建同一个 UID、在 NFS 上建家目录、加 Slurm 关联、给家目录的 agent 链上用户 skill，最后打印 JWT。只把 token 和登录方式发给本人 |
| 续签 token | `ssh 5090-10 scontrol token username=<用户> lifespan=$((30*86400))` |
| 每人卡数 | gpu 分区 qos `normal` 每人同时 32 张：`ssh 5090-10 sacctmgr -i modify qos normal set MaxTRESPerUser=gres/gpu=32`，`MaxJobsPerUser=50` 保留。rdev 的 qos `debug` 仍是每人 4 卡：`sacctmgr -i modify qos debug set MaxTRESPerUser=gres/gpu=4`。`deploy.sh` 和 `deploy.sh config` 会写成同样的 GPU 上限 |
| 节点下线 / 恢复 | `ssh 5090-10 scontrol update nodename=ecs-5090-cb2-0035-000N state=drain reason="<原因>"`，然后 `state=resume`。`drain` 会等正在跑的作业结束，不会杀掉它们 |
| 取消作业 | `ssh 5090-10 scancel <id>`。别人的作业先问清楚，或者先确认它确实已经卡死、白占卡 |
| 改分区、默认值、提交插件 | 改 `scripts/cluster/deploy/conf/slurm.conf` 或 `job_submit.lua`，然后 `bash scripts/cluster/deploy/deploy.sh config`。它会 `scontrol reconfigure`，正在跑的作业不受影响 |
| 改 `robodojo-job`、`rimg`、`rdev`、`rjob`、网关、prolog/epilog、用户 skill | `bash scripts/cluster/deploy/deploy.sh tools`（会重启网关，提交接口断几秒） |
| Apptainer、镜像源、Vulkan 绑定 | `bash scripts/cluster/deploy/deploy.sh images` |
| sshd 规则 | `bash scripts/cluster/deploy/deploy.sh ssh` |
| OBS 凭证和 `/obs` 挂载 | `HUAWEI_OBS_AK=.. HUAWEI_OBS_SK=.. bash scripts/cluster/deploy/obs_setup.sh` |
| 节点装系统包 | 改 `scripts/cluster/deploy/node_setup.sh`，到每台执行（`ssh 5090-1N 'bash -s 192.168.0.24' < scripts/cluster/deploy/node_setup.sh`；5090-10 要加 `controller`，`bash -s 192.168.0.24 controller`） |
| 共享 CUDA 工具链 | `/shared/opt/cuda-12.8`，由 `deploy.sh tools` 生成，已经存在就不会重做 |
| 公共镜像 | 放在 `/shared/images/common/`，用 root 写到 `/scratch/shared/images/common/`。例如 `sim-base-v1.sif`，从 `deploy/conf/sim-base.def` 构建，构建命令写在文件开头；`robodojo-isaac-v2.sif` 的定义在 `deploy/conf/isaac/`（v1 的原料已删，重建要从 5090-2 重新拷 conda 环境，平时用 OBS 备份 `Employee/chongzheng/images/`）。`robodojo-sim` 用的资产库副本和 Kit 扩展在 `/shared/opt/robodojo/`（root 只读，不计限额），资产库要更新时从 `5090-2:/data/robodojo-assets/` rsync 到 `/scratch/shared/opt/robodojo/robodojo-assets/` |
| 存储限额和清理 | 每台的 `robodojo-storage.timer` 每小时运行 `/usr/local/bin/robodojo-storage`（日志 `journalctl -u robodojo-storage`），规则在脚本开头：`/shared/tmp` 3 天、`/scratch/tmp` 7 天没改动删除（改动 = mtime 和 ctime 较晚者；`/scratch/tmp` 跳过在该节点有进程的用户），Docker 缓存 30 天、节点镜像副本 14 天没用删除（`rimg` 每次使用会刷新 `.<镜像>.lock` 的 mtime）。5090-10 统计家目录 + 个人镜像，写 `/shared/usage.{json,txt}`、`/etc/slurm/storage_quota`（每行 `<uid> block|warn <说明>`：`job_submit.lua` 对 block 拒绝提交、对 warn 放行并显示警告；网关从 usage.json 读同样的结果）。默认软限 100 GB / 硬限 200 GB / 宽限 3 天；单人放宽写 5090-10 `/etc/robodojo-cluster/quota.json`（`{"<user>": [软限GB, 硬限GB]}`，不在仓库里），再 `systemctl start robodojo-storage` 立即生效。改规则前先 `robodojo-storage --dry-run` 看会删什么 |
| 镜像用途 | 计算平台 Slurm 页的「镜像」表列出 `/shared/images/*/*.sif`（集群网关 `/gw/v1/admin/images`，面板 `/slurm/images` 缓存 60 s）。用途先查 `gateway/images.json`（Docker 缓存按引用、其余按 `/shared/images/...` 路径），再看镜像的 `description` 标签或 `%help` 首行。新增公共镜像或常用 Docker 镜像时补一条，`deploy.sh tools` 部署 |

`deploy.sh` 不带参数会全部重装一遍。它可以重复执行，会保留密钥、数据库密码和各种 secret，但会重启 slurmctld 和网关，平时只跑需要的那一个子命令。

### 看板（阿里云）

- 源文件在 `scripts/cluster/panel/`：`slurm_panel.py`、`slurm.html`、`dlc.html`、`bzf.css`、`bzf.js`、`dlc_push.py`。
- 在阿里云上的位置：`/root/dsw-management-panel/` 和它下面的 `templates/`。用户 skill 也放在这里：`../SKILL.md` 改名为 `slurm_skill.md`，`../DLC_SKILL.md` 改名为 `dlc_skill.md`，数采 skill `../DATAGEN_SKILL.md` 改名为 `datagen_skill.md`，看板的 `/slurm/skill.md`、`/slurm/datagen-skill.md` 就是从这里下载的。
- 上传前先备份成 `*.bak-<日期时间>`。阿里云的 ssh 会先打印一句问候语，scp 会因此失败，所以用 `ssh Aliyun 'cat > <路径>' < 本地文件` 上传。
- 上传后执行 `ssh Aliyun systemctl restart dsw_gpu_panel`（模板有缓存，不重启看不到改动），再用 `md5sum` 核对两边文件一致。
- 两个 secret 不要打印出来：`.slurm_admin_secret` 要和 5090-10 上 `/etc/robodojo-cluster/gateway.env` 里的 `ADMIN_SECRET` 相同；`.dlc_push_secret` 要和 dsw-1 上的 `/root/dlc-push/secret` 相同。
- 改了 `SKILL.md`（或 `DATAGEN_SKILL.md`）要同步到两处：
  - 5090-10 的 `/shared/skills/robodojo-slurm/SKILL.md`（`robodojo-datagen-ops/SKILL.md`，`deploy.sh tools` 会做）；
  - 阿里云的 `slurm_skill.md`（`datagen_skill.md`，要手动上传）。

## 排障

先看作业自己的日志（`scontrol show job <id>` 里的 `StdOut`），再看 `5090-10:/var/log/slurm/slurmctld.log` 和对应节点的 `/var/log/slurm/slurmd.log`。下面是已经遇到过的问题，详细原因在 README：

| 现象 | 原因和处理 |
| :-- | :-- |
| 提交时报 `/shared/home/<user> 加 /shared/images/<user> 共 N GB，超过…` | 存储超限被暂停提交。让用户把数据移到 OBS 或删掉，下一个整点自动恢复；急用时 `systemctl start robodojo-storage` 立刻重算，或在 `quota.json` 里给他放宽 |
| 排队原因是 `QOSMaxGRESPerUser` | 已经用满每人 GPU 上限：gpu 分区（qos normal）32 张，debug / rdev 4 张（debug 超限直接拒绝）。这是正常现象 |
| 排队原因是 `Resources` 或 `Priority`，可是有空卡 | 先看 `scontrol show job` 要的 CPU 和内存：一张卡默认配 30 线程、160000 MB。纯 CPU 作业如果没写 `--mem`，由 `job_submit.lua` 按每线程 5333 MB 补上；插件没生效的话，这种作业会申请整台机器的内存 |
| 节点重启后变成 `down`，日志是 `can't stat gres.conf file /dev/nvidia0` | slurmd 比驱动先启动。`slurmd-gpu.conf` 会每 30 s 自动重试，还不行就 `systemctl restart slurmd`，再 `state=resume` |
| 多机 torchrun 卡在 rendezvous 汇合 | 检查 `/etc/hosts` 里有没有 `127.0.1.1 <主机名>`（cloud-init 会写回来）：`deploy.sh config` 的 `install_hosts` 会删掉这行，并关掉 cloud-init 的改写 |
| NCCL 报 `illegal memory access`（内核 Xid 13/43） | PyTorch 2.7.1 自带的 NCCL 2.26.2 在这批机器上必崩，让用户换成 2.8 或 2.9 的镜像或 wheel |
| 双机 NCCL 很慢（不到 1 GB/s） | 跨机正常值是 3.2～3.5 GB/s（25 Gbit/s 以太网，没有 RDMA）。明显更低时，先看作业步骤是不是只拿到了 2 个 CPU（`robodojo-job` 按 `SLURM_JOB_CPUS_PER_NODE` 给满） |
| Isaac Sim 卡在第一帧、段错误，或相机拿到空图 | 驱动文件加载了两次：`vulkaninfo --summary` 里同一张卡出现两次。`/usr/share/vulkan/icd.d/` 下不能有 `nvidia_icd.json`；容器靠 `apptainer.conf` 里的 `bind path = /etc/vulkan/...` 看到驱动（`deploy.sh images` 负责）。处理后用 `isaac_render_check.py` 复测（见下面「验收」） |
| 容器里找不到 Vulkan 设备，或 `libEGL`、`libgthread` 缺失 | 检查上面那条绑定在不在。PyTorch 官方镜像本来就缺渲染库，让用户改用 `/shared/images/common/sim-base-v1.sif` |
| 新用户第一个带 OBS 的 rjob 失败（`Please set ak, sk and endpoint`） | obsutil 第一次运行的问题，`robodojo-job` 会自动重试一次。还是失败就检查 `/etc/robodojo-cluster/obsutil.conf` |
| rjob 里的 `$RANK` 等变量没有展开 | 用户把命令写成了多个参数。要写成单引号括起来的一个参数，`slurm.py` 见到 `$` 会拒绝提交 |
| `/obs` 下 `rm`、`mv` 报 I/O 错误 | 现在用的 key 不允许删除 OBS 对象，这是有意的。覆盖同名文件可以，删除只能在 OBS 控制台做 |
| `/obs` 卡住或空了 | `systemctl status robodojo-obs@Employee`。重启前先确认没有作业在读写，块缓存在 `/scratch/rclone-cache` |
| 看板数据不更新 | `systemctl status slurm-tunnel`（阿里云）和 `robodojo-slurm-gateway`（5090-10）；DLC 那页看 dsw-1 的 `push.log` |
| 容器里以 root 运行时找不到 conda 等文件 | apptainer 会把当前目录和 `$HOME` 绑进容器，root 的 `/root` 会盖住镜像里的 `/root/...`。先 `cd` 到其他目录，用 `--home <目录>:/home/x` 指定家目录 |

查问题时尽量逐层排除：分别用 root 和普通用户，在 Slurm 内和 Slurm 外，跑同一个最小测试。哪一层开始出问题，问题就在那一层。

## 改动流程

1. 从最新的 `origin/main` 开一个 worktree 和短分支，例如 `<名字>/cluster-<描述>`（见仓库 `CLAUDE.md`）。
2. 改 `scripts/cluster/` 下的文件。集群是按仓库部署的，在节点上手改的东西必须回写进仓库，否则下次 `deploy.sh` 会把它覆盖掉。
3. 运行 `python -m pytest -q scripts/cluster/test_cluster.py`、`ruff check` 和 `ruff format --check`（检查改过的 py 文件）、`bash -n`（检查改过的 sh 文件），以及 `git diff --check`。
4. 用对应的 `deploy.sh <子命令>` 部署，再按下面的「验收」实际跑一遍，证据要是作业号和日志。
5. 更新 `scripts/cluster/README.md`（根因和实测数字），用户用法有变化时也要更新 `SKILL.md` 和 `panel/slurm.html`，然后同步看板。
6. 在 `HANDOFF.md` 的「最近任务」里写清楚：改了什么、怎么验证的、还剩什么。
7. 提交信息写成 `[scripts] fix: ...`，`gh pr create --repo Zheng-Chong/BanzhiFlywheel`，CI 通过后合并，然后删掉分支。

改分区、默认值或提交规则这类会影响所有人的配置，要先跟用户说明再做。

## 验收

用测试账号 demo（`ssh 5090-10 'su - demo -c "..."'`）。脚本在 `5090-10:/shared/home/demo/t/`，用 root 写这个目录时走 `/scratch/shared/home/demo/t/`，因为 `/shared` 是 root_squash。

| 验什么 | 怎么跑 | 通过标准 |
| :-- | :-- | :-- |
| 调度和 GPU 隔离 | `srun -p gpu --gres=gpu:2 -t 5 bash ~/t/env.sh` | 只看到 2 张卡 |
| 单机和双机 NCCL | `IMG=pytorch/pytorch:2.9.1-cuda12.8-cudnn9-runtime sbatch -N 2 ~/t/nccl.sbatch`（默认镜像是会崩的 2.7.1，一定要覆盖） | 单机约 12 GB/s，双机 3.2～3.5 GB/s |
| rjob、OBS 和镜像 | `rjob submit --gpus 1 --image ... --input ... --output obs://.../Employee/demo/... -- 'nvidia-smi -L'` | 状态 `COMPLETED`，OBS 上能看到输出 |
| MuJoCo 渲染 | `IMG=/shared/images/common/sim-base-v1.sif sbatch ~/t/libero_img.sbatch`（默认的 PyTorch 镜像缺 libEGL）；`~/t/egl_renderer.py` 打印 GL_RENDERER | `~/t/out-libero-<作业号>/` 里有正常的图，GL_RENDERER 是 RTX 5090 |
| SAPIEN 渲染 | `sbatch ~/t/robotwin.sbatch`（先跑 RoboTwin 的 `test_render.py`，再采 2 条） | 渲染自检通过，采到 2 条 |
| Isaac Sim 渲染 | 1 卡作业里在 `~/robodojo-runs/<run>/` 下跑 `robodojo-sim python /shared/opt/robodojo/isaac_render_check.py` | 打印 `[rt] cpu rgb (240, 320, 4)`，均值不为 0 |
| rdev | `rdev 1 1 nvidia-smi -L`，交互模式和非交互模式各试一次 | 都能看到 1 张卡 |

做完后清理测试时拷到节点上的大文件（`/scratch/tmp/...`）。OBS 上的对象删不掉，所以测试输出统一写到 `Employee/demo/slurmtest/`，不要另建目录。

## 不要做

- 不要在节点上手改配置却不回写仓库，也不要绕过 `deploy.sh` 去重启 slurmctld 或 slurmdbd。
- 不要把 JWT、OBS 的 AK/SK、`ADMIN_SECRET`、push secret 打到输出、日志或提交里。确实需要核对时，只比较 md5。
- 不要为了腾卡去 kill 别人的作业或进程。不要动 5090-2 上的数据平台（`/opt/r2s-platform`、`/data/r2s-platform/state`、`r2s-platform` 服务）。
- 不要在 OBS 上随手建目录或文件，它们删不掉。
- 不要把节点重新分区、重装驱动，也不要改 cgroup 或 sshd 规则，除非已经和用户确认，并且准备好了回退办法。改 sshd 前先保留一个能登录的会话。
