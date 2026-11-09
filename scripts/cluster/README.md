# 5090 Slurm 试点集群（类 PAI-DLC）

5090-10～15（华为云 ECS `ecs-5090-cb2-0035-0001..0006`，各 8×RTX 5090 / 264 线程 / 1.5 TB，Ubuntu 22.04，驱动 580，内网 192.168.0.0/24）组成的 Slurm 26.05.5 集群。agent 在 DSW、本机或任何能访问面板的地方，用自己的 Slurm JWT 提交、查看、取消作业，体验对齐 `scripts/datagen/g1d_train_dlc.py` 的 DLC 流程。

```
DSW / 本机 agent ── slurm.py ──┐
浏览器 /slurm 页面 ────────────┤  http://123.56.183.38:10100/slurm/api  （面板 dsw_gpu_panel，阿里云）
                               ▼
              slurm-tunnel.service（SSH 转发，仅 permitopen 192.168.0.24:6821）
                               ▼
5090-10  robodojo-slurm-gateway :6821 ── slurmrestd 127.0.0.1:6820 (JWT) ── slurmctld / slurmdbd(MariaDB)
                               ▼
5090-10..15  slurmd + /usr/local/bin/robodojo-job（cgroup v1 隔离 CPU/内存/GPU）
             分区 gpu = 5090-11..15（训练，默认）；debug = 5090-10（登录机自己的 8 卡，rdev 交互用）
             /scratch = 本机 2 TB 数据盘（作业目录 + OBS 缓存）   /shared = 5090-10 NFS（日志、代码包、家目录）
             /obs/Public、/obs/Employee = OBS 挂载（rclone，块缓存在 /scratch/rclone-cache，rjob 组可读写）
```

## 登录机（类 DSW）：5090-10

每人一个 Linux 账号（管理员 `PUBKEY=<公钥文件> add_user.sh <姓名>`），`ssh -p 34152 <姓名>@116.63.180.90` 登录，家目录 `/shared/home/<姓名>` 在 NFS 上，训练节点上的作业看到同一份文件。不用 token：

```bash
rdev 2 8                          # debug 分区 2 张卡、8 小时的 shell（每人最多 4 卡、单次 24 h，超限立即拒绝）
rdev 1 4 jupyter lab --no-browser --port 8888   # 本机 ssh -p 34152 -L 8888:localhost:8888 <姓名>@116.63.180.90
sbatch -p gpu --gres=gpu:4 train.sbatch           # 原生 Slurm，直接排队到训练池
rjob submit --gpus 4 --input ... --output ... -- python train.py   # 同 slurm.py（OBS 输入输出、代码打包），自动签 token
```

- 登录会话（`user-<uid>.slice`）看不到 GPU，限 8 核 / 64 GB；GPU 只从 `rdev` 或作业拿，避免绕过排队直接占卡。
- 原生 `sbatch`/`srun` 不经过网关的 OBS 输出路径检查（key 本来就删不了东西）。

## 用户（集群外：DSW、本机、agent）

```bash
export SLURM_JWT=<token>          # 或写入 ~/.config/robodojo/slurm_jwt
python scripts/cluster/slurm.py submit --name smoke --gpus 1 --wait -- nvidia-smi -L
python scripts/cluster/slurm.py submit --name train --gpus 4 --code . \
    --input data=obs://yw-2030-extern/Public/datasets/<name>/v1/ \
    --output obs://yw-2030-extern/Employee/<user>/runs/train-001/ --sync-every 600 \
    --setup 'source <env>/bin/activate' -- torchrun --nproc_per_node=4 train.py
python scripts/cluster/slurm.py list --history | status <id> | logs <id> -f | cancel <id> | nodes
```

- 作业里有 `RANK`/`NODE_RANK`（节点序号）、`WORLD_SIZE`（节点数）、`NPROC_PER_NODE`、`MASTER_ADDR`、`MASTER_PORT`（同 DLC 的 PyTorchJob），`RJOB_INPUT_<NAME>`、`RJOB_OUTPUT_DIR`。
- 输入按来源字符串在每个节点缓存一次、后续作业复用，所以 OBS 路径要带版本；`refresh` 才重新下载。下载用 32 路并发（11-06 在 5090-12 实测：多文件约 4.7 GB/s，单个 2 GB 文件约 1 GB/s；obsutil 默认 5 路只有约 220 MB/s）。
- 不想整份下载时直接读写 `/obs/Public/...`、`/obs/Employee/...`。所有人共用一个 key：OBS 分不清谁删了什么，`rm` 在挂载里就是真删；`Public/` 只在 key 的 IAM 策略禁止删除时才挂成可写，`obs_setup.sh` 每次先探测（删一个不存在的键，403 AccessDenied 才可写，204 则 Public 只读）。写入先落本机缓存、关闭文件后上传；别人新上传的文件最多 5 分钟后可见。现用 key（IAM 用户 yw-2030Lab-extern）在整个桶都不能删除（11-06 实测 Employee/ 也 403），所以挂载里 `rm`、`mv`（复制后删原件，会留下两份）、先写临时文件再改名的工具（rsync、编辑器）都会报 I/O 错误；覆盖同名文件仍可以。实测（11-06，1.99 GB 单文件 / 1 GB 写入）：读 5090-13 0.81 GB/s、另 9 台 0.36 GB/s；`cp` 写入 0.4–0.8 GB/s，约 5–10 s 后在 OBS 可见。整份数据要快就用作业的 `--input`（32 路，约 4.7 GB/s）。另外 9 台 5090（5090-1～6、rtx5090-162/180/138）也挂同样两个目录，只给 root；盘上空闲 ≥40 GB 的开 20 GB 写缓存（至少留 10 GB），否则不缓存（只能顺序写，如 `cp`）。覆盖项在各机 `/etc/robodojo-cluster/obs-mount.env`、`obs-mount-<Public|Employee>.env`（`OBS_RW=--read-only`）。
- 输出只能写 `Employee/<user>/`；`Public/` 要 `--allow-public` 且目标前缀为空（只增不删），任何环节都不删 OBS 上的对象。上传并核对文件数后作业才 `COMPLETED`；上传失败作业失败、工作目录保留 3 天。
- 看板：<http://123.56.183.38:10100/slurm>（面板首页右上角「Slurm 看板」），只读，类似 DLC 任务列表：运行中、排队中（分区内按优先级的位次和原因）、最近 3 天已结束的任务（资源、GPU 资源效率 = 运行期所占卡的平均利用率，面板每 30 s 采样）和节点 GPU 占用，不用登录也不能提交；和面板首页一样可切白天 / 夜间 / 跟随系统。页面底部是提交说明，agent 用的 skill 是 `scripts/cluster/SKILL.md`（看板 `/slurm/skill.md` 可下载；5090-10 上在 `/shared/skills/robodojo-slurm/`，`add_user.sh` 给新账号链进 `~/.claude`、`~/.codex`、`~/.cursor` 的 skills 目录）。

## 管理员（本机需有 `~/.ssh/config` 的 5090-10..15 和 Aliyun 别名）

| 操作 | 命令 |
| --- | --- |
| 编译 deb（一次） | `ssh 5090-13 'bash -s' < scripts/cluster/deploy/build_slurm.sh` |
| 部署 / 更新 | `bash scripts/cluster/deploy/deploy.sh`（只更新脚本：`... deploy.sh tools`） |
| 加用户并签发 token | `[PUBKEY=<公钥文件>] bash scripts/cluster/deploy/add_user.sh <name> [account] [days]`（带公钥才能登录 5090-10） |
| 改分区 / QOS | 改 `conf/slurm.conf` 后 `bash scripts/cluster/deploy/deploy.sh config`；debug 配额 `sacctmgr modify qos debug set MaxTRESPerUser=gres/gpu=N` |
| 配 OBS 凭证和 `/obs` 挂载 | `HUAWEI_OBS_AK=.. HUAWEI_OBS_SK=.. bash scripts/cluster/deploy/obs_setup.sh [endpoint] [host ...]`（默认 15 台；挂载服务 `robodojo-obs@Public` / `@Employee`） |
| 节点上下线 | `ssh 5090-10 scontrol update nodename=ecs-5090-cb2-0035-000N state=resume`（或 `drain reason=...`） |
| 配额 | `sacctmgr modify qos normal set MaxTRESPerUser=gres/gpu=16`，账户 `robodojo` |

面板侧文件（`panel/`）：`slurm_panel.py`、`templates/slurm.html`、`../SKILL.md`（改名 `slurm_skill.md`）放到 Aliyun `/root/dsw-management-panel/`，首页 `templates/index.html`（不在仓库里）顶栏有指向 `/slurm` 的按钮，`app.py` 在 `db = DatabaseManager()` 后注册 `slurm_bp`，管理密钥 `.slurm_admin_secret` 与 5090-10 `/etc/robodojo-cluster/gateway.env` 的 `ADMIN_SECRET` 相同；`slurm-tunnel.service` 放到 Aliyun systemd；`systemctl restart dsw_gpu_panel` 生效（模板有缓存）。

测试：`python -m pytest -q scripts/cluster/test_cluster.py`（CPU）；集群端到端见 HANDOFF 2026-11-06 一节。
