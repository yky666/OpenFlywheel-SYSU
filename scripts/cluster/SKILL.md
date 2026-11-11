---
name: robodojo-slurm
description: 在 5090 Slurm 集群上调试和提交 GPU 任务（登录机 5090-10，类 PAI-DSW + DLC）。在 5090-10 上要用 GPU、跑训练/评测/数据生成、查看排队或日志、读写 /obs 数据时使用。
---

# 5090 Slurm 集群：在登录机上调试和提交任务

你在 5090-10（登录机）上以自己的 Linux 账号工作；如果 agent 跑在用户自己的电脑上，下面的命令都通过 `ssh -p 34152 <拼音>@116.63.180.90 '<命令>'` 在登录机上执行（先 `whoami` 确认账号）。登录 shell **没有 GPU**（`nvidia-smi` 会报 NVML 错误，这是有意的）；GPU 只能通过 Slurm 拿到。看板：<http://123.56.183.38:10100/slurm>（运行、排队、完成的任务和排队位次）。

## 集群和配额

| 分区 | 节点 | 用途 | 限制 |
| --- | --- | --- | --- |
| `gpu`（默认） | 全部 8 台 | 训练、评测、批量任务，排队 | 每人同时最多 32 卡、50 个任务；单任务最长 7 天，默认 4 小时 |
| `debug` | 全部 8 台 | 交互调试（`rdev`） | 每人最多 4 卡，单次最长 24 小时；超限直接拒绝；排队时排在批量任务前面 |

5090-7～14 共 8 台，每台 8×RTX 5090 32 GB，共 64 张卡，是一个卡池：两个分区只是两套规则。`rdev` 优先拿登录机 5090-10 的卡，那里满了就去训练节点；批量任务先排满其余 7 台，最后才用 5090-10。卡池满时 `rdev` 也要等，但不会挤掉正在跑的任务。每张卡默认配 30 个 CPU 线程和 160 GB 内存。按整卡申请。不要 GPU 的任务（数据预处理、编译）写 `-c <线程数>`，默认每线程 5.3 GB 内存，不够时写 `--mem`。

## 文件和环境

- 家目录 `/shared/home/<你>` 是 NFS，登录机和所有训练节点看到同一份：代码、虚拟环境、小文件放这里。
- 运行环境二选一：
  - **容器镜像**（推荐，与 DLC 一样指定镜像）：`rimg exec <镜像> <命令>`、`rjob submit --image <镜像>`、`rdev --image <镜像>`，用 Apptainer 运行，GPU、`/shared`、`/scratch`、`/obs`、家目录和当前目录都和宿主机一样。镜像写 Docker 引用：Docker Hub 的（如 `pytorch/pytorch:2.9.1-cuda12.8-cudnn9-runtime`）经集群内网镜像源拉取，`nvcr.io`、`ghcr.io`、`quay.io`、`registry.cn-beijing.aliyuncs.com` 直接拉；也可以是自己 `apptainer build` 的 `.sif` 文件（放 `/shared/images/<你>/`）。第一次用某个镜像时全集群转换一次（几 GB 的镜像要几分钟到十几分钟），之后几秒启动；`rimg ls` 看已有的镜像，`rimg pull <镜像>` 可以提前转换。标签按名字缓存，用带版本的标签，不要用 `latest`。RTX 5090 需要 CUDA 12.8 以上，多卡训练还要 **PyTorch ≥ 2.8**：PyTorch 2.7.1（镜像和 pip 包）自带的 NCCL 2.26.2 在这批机器上一做 all-reduce 就报 `illegal memory access`；只能用 2.7 时先 `pip install -U 'nvidia-nccl-cu12>=2.27'`。
  - **自建镜像**：在登录机上以现成镜像为底叠加依赖。节点连不上 Docker Hub，定义文件里不要写 `Bootstrap: docker`，先 `rimg pull` 拿到本地 SIF 再用 `localimage`：

    ```bash
    base=$(rimg pull pytorch/pytorch:2.8.0-cuda12.8-cudnn9-devel | tail -1)   # 打印本节点上的 SIF 路径
    mkdir -p /shared/images/$USER
    cat > myenv.def <<EOF
    Bootstrap: localimage
    From: $base

    %labels
        description transformers 4.46 训练环境

    %post
        pip install --no-cache-dir -i https://mirrors.aliyun.com/pypi/simple --retries 10 --timeout 60 transformers==4.46.0
    EOF
    APPTAINER_TMPDIR=/scratch/tmp apptainer build --fakeroot /shared/images/$USER/myenv-v1.sif myenv.def
    rjob submit --image /shared/images/$USER/myenv-v1.sif ...   # rdev --image、srun rimg exec 同样写这个路径
    ```

    `%post` 里 pip 走 PyPI 镜像；apt 先把源换成 `mirrors.huaweicloud.com`（`sed -i -E 's#https?://(archive|security)\.ubuntu\.com#http://mirrors.huaweicloud.com#g' /etc/apt/sources.list`），否则很慢。`devel` 镜像带 nvcc，要编译 CUDA 扩展时用它做底。文件名带版本，改了依赖就换个名字（节点按大小和修改时间刷新本地副本）。也可以在自己电脑上 `docker build` 后推到 `registry.cn-beijing.aliyuncs.com` 的仓库直接用 Docker 引用，或 `apptainer build x.sif docker-archive://x.tar` 后把 `.sif` 传到 `/shared/images/$USER/`。只差几个包时不必建镜像：`rimg exec <镜像> pip install --user <包>` 装进 NFS 家目录的 `~/.local`，所有节点可见。
  - **自己的虚拟环境**：节点系统 Python 3.10，在家目录建 `python3 -m venv ~/envs/main`，任务里 `source ~/envs/main/bin/activate`；要别的 Python 版本就装 Miniforge（`https://mirrors.tuna.tsinghua.edu.cn/github-release/conda-forge/miniforge/LatestRelease/Miniforge3-Linux-x86_64.sh`，装到 `~/miniforge3`）。节点只有驱动没有 CUDA 工具链；编译 CUDA 扩展（cuRobo、flash-attn、pytorch3d 等）时 `export CUDA_HOME=/shared/opt/cuda-12.8 PATH=/shared/opt/cuda-12.8/bin:$PATH TORCH_CUDA_ARCH_LIST=12.0`，在 CPU 作业里编（`sbatch -c 32`，登录 shell 只有 8 核）。
- 公网是共享出口，单个连接 1–14 MB/s 且常断。pip 用 `-i https://mirrors.aliyun.com/pypi/simple --retries 10 --timeout 60`，大 wheel（torch、nvidia-*）再加 `--resume-retries 30`（pip ≥ 25.1）；镜像里已有的 torch 不要再下一遍（`pip install --target` 或 `--no-deps`）。GitHub 能连但常卡住：clone 卡住时下载 `https://ghfast.top/https://github.com/<组织>/<仓库>/archive/refs/tags/<标签>.tar.gz`。大文件（数据、checkpoint）放 OBS，不走公网。
- OBS 桶 `yw-2030-extern` 挂在每个节点的 `/obs/Public`、`/obs/Employee`，可以直接读写。共用的 key **不能删除**对象：`rm`、`mv`、先写临时文件再改名的工具（rsync、部分编辑器）会报 I/O 错误；`cp` 新文件和覆盖同名文件可以。自己的输出写到 `/obs/Employee/<你>/...`。别人新上传的文件最多 5 分钟后在挂载里可见。
- 大数据集要读很多遍时，用 `rjob --input` 先拷到节点本地盘（32 路并发，约 4.7 GB/s，同一来源只下载一次），比从挂载直接读快。
- 节点本地盘 `/scratch`（2 TB）放临时文件；任务结束后不保证保留。`/scratch/tmp` 里 7 天没改动、且你在该节点上没有进程的文件会被自动删除。
- **存储限额**：每人 `/shared/home/<你>` 加 `/shared/images/<你>` 软限 100 GB（超过后提交作业会收到警告，3 天内不清理就暂停提交新作业）、硬限 200 GB（超过立即暂停），运行中的作业不受影响，清理后下一个整点恢复。用量每小时统计，看 `cat /shared/usage.txt` 或计算平台 Slurm 页。长期数据、checkpoint 放 OBS；中间产物放 `/shared/tmp/<你>`（不计入限额，3 天没改动的文件自动删除；"改动"取修改时间和放进来的时间中较晚的）。没用过 30 天的 Docker 缓存镜像、各节点 14 天没用的本地镜像副本也会被删，下次使用时自动重新拉取。

## 仿真和渲染（无显示器）

作业里只有分到的卡，渲染走 NVIDIA 的 EGL（OpenGL）或 Vulkan，不需要 X 或虚拟显示。

- **宿主机 venv**：节点装了 EGL、OSMesa、Vulkan 的系统库。MuJoCo/robosuite/LIBERO 设 `MUJOCO_GL=egl PYOPENGL_PLATFORM=egl`；SAPIEN（RoboTwin、ManiSkill）直接用 Vulkan。
- **容器**：PyTorch 官方镜像缺 `libEGL`、`libglib`、Vulkan loader，渲染会报 `libgthread-2.0.so.0`/`libEGL.so.1` 找不到。用集群的仿真底镜像 `/shared/images/common/sim-base-v1.sif`（PyTorch 2.9.1 + 这些库，已设 `MUJOCO_GL=egl`），或以它为 `localimage` 底自建；仿真包可以 `rimg exec <镜像> pip install --target ~/pylibs/<名字> ...`，任务里 `PYTHONPATH=~/pylibs/<名字>`。
- 检查是否真在 GPU 上渲染：`python -c "import mujoco; from OpenGL import GL; c=mujoco.GLContext(64,64); c.make_current(); print(GL.glGetString(GL.GL_RENDERER))"` 应打印 `NVIDIA GeForce RTX 5090`；`vulkaninfo --summary` 应列出 RTX 5090，分到几张卡就列几张（同一张卡列两次说明加载了两份 `nvidia_icd.json`，Isaac Sim 会卡死）。
- LIBERO：PyTorch ≥ 2.6 时设 `TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD=1`，否则读初始状态时报 `weights_only` 错误。退出时的 `EGLError` 是 PyOpenGL 析构的已知提示，不影响结果。
- RoboTwin：`requirements.txt` 固定的 torch 2.4.1 没有 RTX 5090 的内核，改装 torch 2.8；它固定的 cuRobo v0.7.8 要按上面的 nvcc 方法编译（先 `pip install setuptools==69.5.1 setuptools_scm`，下载源码包时加 `SETUPTOOLS_SCM_PRETEND_VERSION=0.7.8`）。
- RoboDojo（Isaac Sim）：在作业里用 `robodojo-sim <命令>`，它在公共镜像 `/shared/images/common/robodojo-isaac-v2.sif`（Isaac Sim 5.1 + RoboDojo conda 环境、IsaacLab、cuRobo、ffmpeg）里运行命令，路径和 5090-2 一样：资产库 `/data/robodojo-assets`（只读，来自 `/shared/opt/robodojo/robodojo-assets`），运行目录 `~/robodojo-runs/<run>/` 对应 `/data/robodojo-runs/<run>/`（`SIM_RUNS` 可改根目录）。在运行目录里执行，例如 `cd ~/robodojo-runs/my-run/repo && robodojo-sim python scripts/datagen/collect.py ...`；Slurm 下渲染要的设置（Vulkan、NGX、Kit 缓存）都已处理，自检 `robodojo-sim python /shared/opt/robodojo/isaac_render_check.py` 应打印 `[rt] cpu rgb (240, 320, 4)`。每张卡最多 4 个仿真进程（每个约 6.5 GB 显存）；数采注意事项见 `robodojo-datagen-ops` skill。

## 交互调试：`rdev`

```bash
rdev 2 8                     # 2 卡、8 小时的 shell；退出即释放
rdev 1 4 python train.py     # 直接在 1 张卡上跑一条命令
rdev --image pytorch/pytorch:2.9.1-cuda12.8-cudnn9-runtime 1 4    # 在镜像里开 shell
rdev 1 4 jupyter lab --no-browser --port 8888 --ip 0.0.0.0
# 本机另开终端：ssh -p 34152 -L 8888:<节点>:8888 <你>@116.63.180.90
```

`rdev` 落在别的节点时会先打印 `[rdev] on <主机名> (<内网 IP>)`；端口转发写那个 IP，落在 5090-10 时写 `localhost`。不能直接 ssh 进训练节点，经登录机转发即可。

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
cd ~/code/myproj
srun rimg exec pytorch/pytorch:2.9.1-cuda12.8-cudnn9-runtime \
    torchrun --nproc_per_node=4 train.py --out /obs/Employee/$USER/runs/$SLURM_JOB_ID
EOF
sbatch train.sbatch
```

不用镜像时把 `srun rimg exec <镜像>` 换成先 `source ~/envs/main/bin/activate`。

多机（每个节点一份 torchrun，c10d 汇合）：

```bash
#SBATCH -N 2 --ntasks-per-node=1 --gres=gpu:8
export MASTER_ADDR=$(scontrol show hostnames $SLURM_JOB_NODELIST | head -1)
srun rimg exec pytorch/pytorch:2.9.1-cuda12.8-cudnn9-runtime torchrun --nnodes=$SLURM_NNODES --nproc_per_node=8 \
    --rdzv_backend=c10d --rdzv_endpoint=$MASTER_ADDR:29500 --rdzv_id=$SLURM_JOB_ID train.py
```

节点之间只有约 25 Gbit/s 的以太网，没有 RDMA，卡间也没有 P2P：单机 8 卡 all-reduce 约 12 GB/s，跨两台约 3.4 GB/s。实测 ResNet-50 DDP 单机每卡 1585 img/s，双机 16 卡每卡只剩约 830 img/s。8 卡以内放在一台上；跨机前先确认通信占比小（大 batch、梯度累积），否则比单机还慢。

### `rjob`（类 DLC：打包代码、OBS 输入缓存、输出自动上传）

```bash
rjob submit --name train --gpus 4 --time 2880 --code ~/code/myproj \
    --input data=obs://yw-2030-extern/Public/datasets/<name>/v1/ \
    --output obs://yw-2030-extern/Employee/$USER/runs/train-001/ --sync-every 600 \
    --image pytorch/pytorch:2.9.1-cuda12.8-cudnn9-runtime \
    -- 'torchrun --nproc_per_node=4 train.py --data $RJOB_INPUT_DATA --out $RJOB_OUTPUT_DIR'
```

- 命令写成**一个单引号参数**时，它是在每个节点上运行的 bash 脚本，里面的 `$RJOB_*`、`$RANK` 等在节点上展开；写成多个参数时原样传递、不展开（含 `$` 会直接报错）。
- `--image` 指定镜像（同上）；不给时用节点系统环境，配合 `--setup 'source ~/envs/main/bin/activate'`。
- `--code` 打包目录（git 仓库按 `.gitignore`），任务在解包后的目录里运行。
- `--input NAME=SRC` 在每个节点缓存一次，路径要带版本；任务里用 `$RJOB_INPUT_<NAME>`。
- 写到 `$RJOB_OUTPUT_DIR` 的内容上传到 `--output`（只能在 `Employee/<你>/` 下），上传核对成功后任务才算 COMPLETED。
- 多机时有 `RANK`、`WORLD_SIZE`、`NPROC_PER_NODE`、`MASTER_ADDR`、`MASTER_PORT`：`--nodes 2 --gpus 8 -- 'torchrun --nnodes=$WORLD_SIZE --node_rank=$RANK --nproc_per_node=$NPROC_PER_NODE --master_addr=$MASTER_ADDR --master_port=$MASTER_PORT train.py'`。
- 加 `--wait` 会跟随日志直到结束；agent 一般不加，提交后用 `rjob logs <id>` 查看。

## 查看和管理

```bash
squeue -u $USER                 # 自己的排队/运行任务。REASON：Priority/Resources=在排队；QOSMaxGRESPerUser=已用满每人 GPU 上限（gpu 分区 32 张，debug 4 张）；QOSMaxJobsPerUser=超过每人 50 个任务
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
