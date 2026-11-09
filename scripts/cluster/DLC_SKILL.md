---
name: robodojo-dlc
description: 在阿里云 PAI-DLC 上提交和管理分布式训练作业（工作空间 WS_EAI_2030 / 419331，灵骏配额 pai-quota-eai，每个实例 8 卡）。在 DSW 实例上要跑单机或多机训练、查看 DLC 排队和日志、停止作业时使用。
---

# PAI-DLC：在 DSW 实例上提交分布式训练

你在 DSW 实例（如 dsw-1、dsw-share1）上工作。实例自带 `aliyun` 命令行（不在 PATH 时用 `/etc/dsw/runtime/export_bin/aliyun`）和实例凭证，不用配 AccessKey；先确认能用：

```bash
aliyun pai-dlc ListJobs --region cn-beijing --WorkspaceId 419331 --PageSize 5
```

看板：<http://123.56.183.38:10100/dlc>（整个工作空间的运行、排队、已结束作业，排队位次和各人占用的 GPU，每分钟更新）。

## 资源

- 配额 `pai-quota-eai`（`ResourceId: quotajz7caynwy4i`，灵骏），实例 8 卡；仓库脚本每个实例申请 CPU 160、内存 1600Gi、共享内存 256Gi。按整台申请：多机就是多个 8 卡实例。
- 优先级 1–9，9 最高（仓库脚本默认 9）。配额被占满时排队，位次看看板。
- `JobMaxRunningTimeMinutes` 到点自动停止；每个作业都要设。

## 文件

- DSW 上的 `/mnt/data` 是 OSS `oss://ai-yw2030-oss/2030-EAI/`（ossfs）。作业里挂同一个数据源 `d-88tn5egxf1zduc4xk1` 到 `/mnt/data`，两边看到同一份文件：代码、数据、初始模型和输出都放这里，自己的东西放 `/mnt/data/<你>/...`。
- 实例本地盘（如 `/root/...`）在作业结束后消失；checkpoint 和日志要写回 `/mnt/data`。
- ossfs 上读大量小文件很慢：数据集打成 tar，或在作业开始时多线程拷到本地盘再读（`rsi_train.py` 的 `fetch()`，32 线程）。往 ossfs 写时一次写一个文件（并发写同一目录可能读到旧内容，`rsi_train.py` 的 `mirror()`）。

## 提交

```bash
mkdir -p /mnt/data/<你>/dlc/exp1 && cd /mnt/data/<你>/dlc/exp1
cat > job.json <<'EOF'
{
  "WorkspaceId": "419331", "DisplayName": "<你>-exp1", "JobType": "PyTorchJob",
  "ResourceId": "quotajz7caynwy4i", "Priority": 9, "JobMaxRunningTimeMinutes": 1440,
  "Accessibility": "PRIVATE",
  "DataSources": [{"DataSourceId": "d-88tn5egxf1zduc4xk1", "MountPath": "/mnt/data", "MountAccess": "RW"}],
  "JobSpecs": [{"Type": "Worker", "PodCount": 2, "RestartPolicy": "Never",
    "Image": "acr-gpu-registry-vpc.cn-beijing.cr.aliyuncs.com/gpu/sglang:jepa-wam",
    "ResourceConfig": {"CPU": "160", "GPU": "8", "Memory": "1600Gi", "SharedMemory": "256Gi"}}],
  "Settings": {"EnableRDMA": true},
  "UserCommand": "set -e; cd /mnt/data/<你>/code/proj && bash train.sh"
}
EOF
aliyun pai-dlc CreateJob --region cn-beijing --header Content-Type=application/json --body "$(cat job.json)" | tee job_id.json
```

- `PodCount` 是实例数，`UserCommand` 在每个实例上各跑一次。镜像用 VPC 内的地址（`*-vpc.cn-beijing.cr.aliyuncs.com`）。
- 代码改动频繁时，像仓库脚本那样把代码打成 `code.tar` 放到作业目录，`UserCommand` 里解到本地盘再运行，作业就不受之后改代码的影响。

### 多机：`train.sh`

DLC 给每个实例注入 `RANK`（实例序号）、`WORLD_SIZE`（实例数）、`MASTER_ADDR`、`MASTER_PORT`；每个实例起一个 torchrun。全局 batch = 实例数 × 8 × 每卡 batch。

```bash
torchrun --nnodes=$WORLD_SIZE --node_rank=$RANK --nproc_per_node=8 \
  --master_addr=$MASTER_ADDR --master_port=$MASTER_PORT train.py --out /mnt/data/<你>/runs/exp1
```

只让 `RANK=0` 写共享的输出（checkpoint、汇总日志），其他实例的日志写到各自带序号的文件。

### 仓库里现成的封装

- `scripts/datagen/g1d_train_dlc.py submit --name <run> --dataset /mnt/data/.../x.tar --nodes 4 --steps 6000`：G1-D OpenWAM 后训练，打包代码、提交、轮询到结束、拉回各实例日志（`--no-wait` 提交后就返回）。
- `scripts/datagen/rsi_train.py ... --backend dlc`：RSI 每轮训练。
- 自己写新的提交脚本时复用 `rsi_train.py` 的 `dlc_job()`（任务描述）、`aliyun()`（带重试的 CLI 调用）、`save_pod_logs()`、`fetch()`、`mirror()`。

## 查看和管理

```bash
aliyun pai-dlc GetJob --region cn-beijing --JobId dlc...                 # Status、ReasonCode/ReasonMessage、Pods[].PodId
aliyun pai-dlc GetPodLogs --region cn-beijing --JobId dlc... --PodId <pod> --MaxLines 200
aliyun pai-dlc StopJob --region cn-beijing --JobId dlc...
aliyun pai-dlc ListJobs --region cn-beijing --WorkspaceId 419331 --PageSize 20   # 默认只列自己的；--ShowOwn false 列整个工作空间
```

状态：`Creating`/`Queuing` 在排队，`EnvPreparing` 拉镜像、挂数据，`Running`，结束为 `Succeeded`/`Failed`/`Stopped`。私有作业只有提交人能看详情和日志。

## agent 守则

1. 提交前向用户确认实例数、时长和优先级：一个作业动辄占 16 卡以上，配额是整个工作空间共用的；先看看板上的排队情况。
2. 每个作业都设 `JobMaxRunningTimeMinutes`，`DisplayName` 带上用户名和实验名；把 `job.json` 和返回的 JobId 存到 `/mnt/data/<你>/dlc/<实验>/`。
3. 提交后报告 JobId、实例数、GPU 数和作业目录；轮询状态间隔至少 60 秒，不要长时间阻塞，用户需要时再查。
4. 失败时先看 `GetJob` 的 `ReasonCode`/`ReasonMessage`，再看各实例日志末尾；多机作业先看 `RANK=0`。
5. 不要把密钥写进 `Envs` 或 `UserCommand`：同一工作空间的人用 `ListJobs --ShowOwn false` 能看到。只停止用户自己的作业，不动别人的。
