---
name: robodojo-slurm
description: 在 5090 Slurm 集群上调试和提交 GPU 任务（登录机 5090-10，类 PAI-DSW + DLC）。在 5090-10 上要用 GPU、跑训练/评测/数据生成、查看排队或日志、读写 /obs 数据时使用。
---

# 5090 Slurm 集群：在登录机上调试和提交任务

你在 5090-10（登录机）上以自己的 Linux 账号工作；如果 agent 跑在用户自己的电脑上，下面的命令都通过 `ssh -p 34152 <拼音>@116.63.180.90 '<命令>'` 在登录机上执行（先 `whoami` 确认账号）。登录 shell **没有 GPU**（`nvidia-smi` 会报 NVML 错误，这是有意的）；GPU 只能通过 Slurm 拿到。看板：<http://123.56.183.38:10100/slurm>（运行、排队、完成的任务和排队位次）。

## 集群和配额

| 分区 | 节点 | 用途 | 限制 |
| --- | --- | --- | --- |
| `gpu`（默认） | 5090-11～15，每台 8×RTX 5090 32 GB | 训练、评测、批量任务，排队 | 每人同时最多 16 卡、50 个任务；单任务最长 7 天，默认 4 小时 |
| `debug` | 5090-10 自己的 8 卡 | 交互调试（`rdev`） | 每人最多 4 卡，单次最长 24 小时；超限直接拒绝，不排队 |

每张卡默认配 32 个 CPU 线程和 160 GB 内存。按整卡申请。

## 文件和环境

- 家目录 `/shared/home/<你>` 是 NFS，登录机和所有训练节点看到同一份：代码、虚拟环境、小文件放这里。
- 节点上没有公共 Python 环境（系统 Python 3.10）。在家目录里建自己的环境，例如 `python3 -m venv ~/envs/main`，任务里再 `source ~/envs/main/bin/activate`。节点能访问 PyPI，访问不了 GitHub 和 Docker Hub。
- OBS 桶 `yw-2030-extern` 挂在每个节点的 `/obs/Public`、`/obs/Employee`，可以直接读写。共用的 key **不能删除**对象：`rm`、`mv`、先写临时文件再改名的工具（rsync、部分编辑器）会报 I/O 错误；`cp` 新文件和覆盖同名文件可以。自己的输出写到 `/obs/Employee/<你>/...`。
- 大数据集要读很多遍时，用 `rjob --input` 先拷到节点本地盘（32 路并发，约 4.7 GB/s，同一来源只下载一次），比从挂载直接读快。
- 节点本地盘 `/scratch`（2 TB）放临时文件；任务结束后不保证保留。

## 交互调试：`rdev`

```bash
rdev 2 8                     # debug 分区 2 卡、8 小时的 shell；退出即释放
rdev 1 4 python train.py     # 直接在 1 张卡上跑一条命令
rdev 1 4 jupyter lab --no-browser --port 8888
# 本机另开终端：ssh -p 34152 -L 8888:localhost:8888 <你>@116.63.180.90
```

`rdev` 是同步的：它占着终端直到命令结束。agent 不要用 `rdev` 跑长时间任务，也不要开着空闲的 `rdev` shell，长任务用下面的批量提交。

## 批量任务（排队到 `gpu` 分区）

### 原生 `sbatch`（推荐，最直接）

```bash
mkdir -p ~/jobs && cd ~/jobs    # 在家目录下提交，日志才在训练节点和登录机都可见
cat > train.sbatch <<'EOF'
#!/bin/bash
#SBATCH -p gpu
#SBATCH -J train-demo
#SBATCH --gres=gpu:4
#SBATCH -t 2-00:00:00
#SBATCH -o %x-%j.log            # 相对提交目录，即 ~/jobs/train-demo-<id>.log
source ~/envs/main/bin/activate
cd ~/code/myproj
torchrun --nproc_per_node=4 train.py --out /obs/Employee/$USER/runs/$SLURM_JOB_ID
EOF
sbatch train.sbatch
```

多机：`#SBATCH -N 2 --ntasks-per-node=1`，脚本里用 `srun` 启动每个节点一份，`MASTER_ADDR=$(scontrol show hostnames $SLURM_JOB_NODELIST | head -1)`。

### `rjob`（类 DLC：打包代码、OBS 输入缓存、输出自动上传）

```bash
rjob submit --name train --gpus 4 --time 2880 --code ~/code/myproj \
    --input data=obs://yw-2030-extern/Public/datasets/<name>/v1/ \
    --output obs://yw-2030-extern/Employee/$USER/runs/train-001/ --sync-every 600 \
    --setup 'source ~/envs/main/bin/activate' -- torchrun --nproc_per_node=4 train.py --data $RJOB_INPUT_DATA --out $RJOB_OUTPUT_DIR
```

- `--code` 打包目录（git 仓库按 `.gitignore`），任务在解包后的目录里运行。
- `--input NAME=SRC` 在每个节点缓存一次，路径要带版本；任务里用 `$RJOB_INPUT_<NAME>`。
- 写到 `$RJOB_OUTPUT_DIR` 的内容上传到 `--output`（只能在 `Employee/<你>/` 下），上传核对成功后任务才算 COMPLETED。
- 多机时有 `RANK`、`WORLD_SIZE`、`NPROC_PER_NODE`、`MASTER_ADDR`、`MASTER_PORT`。
- 加 `--wait` 会跟随日志直到结束；agent 一般不加，提交后用 `rjob logs <id>` 查看。

## 查看和管理

```bash
squeue -u $USER                 # 自己的排队/运行任务；REASON 列：Priority/Resources=在排队，QOSMax*=超配额
squeue -p gpu --start           # 预计开始时间
sacct -u $USER -S now-2days -o JobID,JobName,State,Elapsed,ExitCode,NodeList
rjob list --history             # 同上，rjob 提交的任务；rjob logs <id> -f 跟随日志
scancel <id>                    # 取消
sinfo -o "%P %D %T %N"          # 节点状态；drained 的节点暂不接任务
```

## agent 守则

1. 不要在登录 shell 里跑 GPU 或重 CPU 任务（会话限 8 核、64 GB）；有 GPU 的活都走 `rdev` 或 `sbatch`/`rjob`。
2. 每个任务都写 `-t`/`--time`，按实际需要申请卡数；先 `squeue -u $USER` 确认没有重复提交。
3. 提交后报告任务 ID、分区、卡数和日志路径，再按需轮询状态；不要用 `sleep` 长时间阻塞。
4. 失败时先看日志末尾和 `sacct` 的 State/ExitCode：`OUT_OF_MEMORY` 加内存（`--mem`）或减 batch，`TIMEOUT` 加时限或续跑。
5. 不要在 `/obs` 下尝试删除或改名；不写别人的 `Employee/<别人>/`，不往 `Public/` 写，除非用户明确要求。
