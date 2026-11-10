---
name: robodojo-datagen-ops
description: RoboDojo G1-D 仿真数采的实战注意点：单卡多 sim 并行与显存预算、失败轨迹提前结束、以 episode 文件判定完成、代码版本一致、多机/Slurm 分工领取、存储与传输。在 5090 / Slurm / H20 上跑或续跑批量采集、排查采集卡住或"假完成"、估算采集耗时时使用。
---

# RoboDojo 数采注意点

主流程（布局 → 探针 → run_batch → 导出审计 → 回放 → 发布）以仓库 `scripts/datagen/SKILL.md` 为准，数据语义看 `scripts/datagen/CONTRACT.md`。本文件只记跑批时容易踩的坑。

## 1. 单卡多 sim 并行

- **5090（32 GB）每卡最多 4 个 sim**：单个约 6–6.5 GB，4 个峰值约 26 GB、GPU 利用率约 95%；8 个会占满显存，进程卡死不退出。H20（96 GB）用 `--per-gpu 8`。
- 4 个并行的总吞吐约为 1 个的 2.6 倍（单进程时 GPU 多半在等 CPU 物理和 Python）。
- 参考速度（倒豆子 Plus）：每个 sim 约 13.5 分钟一次尝试，单卡 4 sim 约 18 次尝试/小时；按合格率倒推需要的卡时。
- 同一张卡上的 sim **逐个启动**：等前一个日志出现 `env0 step:` 再起下一个（`run_batch.py` 已经这样做，`--start-timeout` 超时重启）。自己写并行脚本时也要遵守，否则一部分进程会永久卡在第一次取相机画面。
- 每个进程只看见自己的卡：`CUDA_VISIBLE_DEVICES=N` 加 `--device cuda:0 --device_id 0`，渲染再补 `--/renderer/activeGpu=N`（Vulkan 不受 `CUDA_VISIBLE_DEVICES` 限制，默认全挤到 0 号卡）。
- 开跑前看卡上已有谁：`nvidia-smi --query-compute-apps=gpu_bus_id --format=csv,noheader | sort | uniq -c`；别人在用的卡不占，已有进程时相应减少 sim 数。

## 2. 失败轨迹提前结束

（待补：提前终止的判据、开关参数、实测提速。改动合并后更新本节。）

原则：判据保守，宁可漏杀也不误杀能成功的轨迹；accepted 回合的录制内容（含松手、收臂、静止尾段）不能变。一批数据中途不要切换是否启用，否则代码版本不一致。

## 3. 完成判定：只信 episode 文件

- **`collect.py` 崩溃时退出码也是 0**，`run_batch` 会把这些布局误记为 `skipped`。完成与否只看 `raw/seed<N>/episode_<j>.json`（accepted 的还要有 hdf5）。
- `--resume` 前先检查 `status.json` 的 `skipped`，误判的要清掉，否则会被永远跳过。
- 常见的"秒退且 exit 0"原因：
  - `XPolicyLab/client_server` 是断掉的软链接，它必须是真实目录，不能链接到可能被归档删除的路径；
  - 运行机的资产库版本旧、缺物体，要与参考库按 sha256 核对后再跑；
  - 镜像里缺 ffmpeg，episode 写到一半抛异常。
- 某个文件夹长时间不涨时，查它剩余单元被谁领着、对应 lane 的 `worker_*.log` 是否在反复崩溃。

## 4. 代码版本一致

- 同一批数据只用一个 commit：运行目录不是 git checkout，`run_batch` 必须传 `--revision <sha>`；插件用 `--plugin` 或 `--expert` 其中一种，整批一致，混用时导出会拒绝合并。
- 采集中途不要热替换运行目录的代码。新改动（如提前终止）留到下一批，或另开新 shard 并单独记录版本。
- 导出前用 cap_runs 或等价脚本核对：每个文件夹达标、无重复布局、全部回合同一个 commit。

## 5. 多机 / Slurm 分工

- 多台机器或多个 Slurm lane 共用一个领取目录（`claim.py` + flock），按单元领取，非 Slurm 一侧用独立前缀（如 `ns-`）。lane 中断后由下一个 lane `--resume` 接着跑。
- 收尾时注意：剩余单元如果全被某一侧领走，另一侧会"无单元可领"提前退出；最后一段要看总缺口，必要时释放领取重派。
- Slurm 上跑 Isaac Sim：
  - `XDG_RUNTIME_DIR` 要指向作业私有的可写目录（Slurm 传来的 `/run/user/<uid>` 在计算节点上不存在，NGX 会无限重试锁文件，导致不出帧）；
  - Vulkan ICD 只加载一份 `/etc/vulkan/icd.d/nvidia_icd.json`（重复的 ICD 会在 `cuMemPoolSetAccess` 段错误）；
  - **不要用 `--/ngx/enabled=false` 规避**：采集用 DLAA，关掉 NGX 会改变画面；
  - 以上都已封装进集群命令 `robodojo-sim`（用法见 `robodojo-slurm` skill「仿真和渲染」）。每人最多 16 卡，每个作业都写 `-t`；gpu lane 剩余时间不足一个单元时不再领新单元。
- 停止：`touch $R/STOP`（跑完当前布局再退出）；紧急情况用 `scancel -n <作业名> -u $USER`。
- 在 ssh 命令里 `pkill -f` 的模式要锚定（如 `"^python -u scripts/datagen/collect.py"`），否则会把这条 ssh 命令自己的 shell 也杀掉。

## 6. 存储与传输

- 原始 HDF5 每回合约 100–180 MB；rejected 回合只留 privileged 的 npz，删掉 hdf5。开跑前 `df -h /data`，大批量写到空间富余的机器。
- OBS 挂载不能删除或改名：用 `cp`，或 `rsync -rt --inplace`；只同步 5 分钟前改过的文件。
- 跨机传数据先导出 LeRobot（倒豆子约 32.5 MB/回合，是 HDF5 的约 1/5），再经 ModelScope 私有仓中转（集群上传约 25 MB/s，dsw-1 16 路下载约 40 MB/s）；跨公网直接 ssh 很慢且容易丢包。
- 令牌和 key 不写进仓库、命令行或日志。

## 7. 监控

- 后台跑（`nohup setsid` 或 sbatch），轮询进度文件和 `status.json`，不要用前台 sleep 干等。
- 进度要按"文件夹 × 目标"统计 accepted；总数达标而某个文件夹不达标，仍然算没完成。
