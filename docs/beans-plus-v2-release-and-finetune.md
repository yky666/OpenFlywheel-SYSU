# 倒豆子 Plus v2：发布 505 条和第二次 DLC 训练（准备稿，2026-11-10）

第二批按配方 `scripts/datagen/recipes/g1d_pour_beans_plus_r1_500.json` 采集（插件 `g1d_pour_beans_plus_v2`，验收 `plus_v2`，专家 `g1d_pour_beans_plus@v3` = `ad0ae5b`，平台轮次 `g1d_pour_beans_plus-r3`），原始数据在 OBS `raw/bp-r1-20261109/<host>/batch/<scene>_<unit>/`。本文是采满 505 条之后的发布和训练步骤，第一批（`g1d_pour_beans_plus_1000`）的做法见 `scripts/datagen/SKILL.md` 和 registry 条目。以下命令都**还没执行**。

命名：数据集 `g1d_pour_beans_plus_v2_505`（条数和配方 folder target 之和一致；不用 `r1`，平台轮次是 r3），平台 `beans_plus@v2`。

## A. 发布

在 `5090-3`（OBS 可读、`/data` 有空间、有 `robodojo-lerobot` 环境）开运行目录，代码用本分支（或合并后的 `main`）：

```bash
R=/data/robodojo-runs/bp-v2-release-<date>; cd $R   # 放仓库副本 + XPolicyLab，和 bp-v2-exporttest-20261110 一样
O=/obs/Employee/chongzheng/raw/bp-r1-20261109
N=g1d_pour_beans_plus_v2_505
# 1. 每个 folder 取前 folder_target 条（unit、host、seed、布局顺序），总数 505；短缺或 revision 不一致会退出
cp /shared/home/chongzheng/bp-r1/data/robodojo-runs/bp-r1-slurm/units_all.json .   # 5090-10 上的文件
/root/miniconda3/envs/RoboDojo/bin/python scripts/datagen/cap_runs.py --units units_all.json --root $O --out runs
# 2. 导出、审计
PYTHONPATH=$PWD:$PWD/XPolicyLab /root/miniconda3/envs/robodojo-lerobot/bin/python scripts/datagen/export.py \
  $(printf -- '--run %s ' runs/*) --episodes 505 --name $N --output lerobot
/root/miniconda3/envs/RoboDojo/bin/python scripts/datagen/audit.py --dataset lerobot/$N
# 3. 平台质检页（Episode 视频）和轮次结果
/root/miniconda3/envs/RoboDojo/bin/python scripts/datagen/qc_publish.py --dataset lerobot/$N --out qc_eval_result \
  --round g1d_pour_beans_plus-r3
rsync -a qc_eval_result/ 5090-2:/data/robodojo-runs/bp-v2-release-<date>/qc_eval_result/
ssh 5090-2 r2s publish /data/robodojo-runs/bp-v2-release-<date>/qc_eval_result eval_result
#    real2sim/collections/g1d_pour_beans_plus-r3/result.json 按 r2 的格式写完后同样 r2s publish
# 4. OBS 留一份终版（只写一次，key 不能删）
cp -a lerobot/$N /obs/Employee/chongzheng/datasets/$N
```

送到 `dsw-1` 再写 OSS tar（DLC 从 OSS 读）。11-10 实测 5090 → `dsw-1` 的 ssh 只有 6–27 KB/s（8 路并行约 2 MB/s 后超时），15.5 GB 走不动；ModelScope 下载在 `dsw-1` 6.5 MB/s。两条路（二选一，要用户定）：

```bash
# a. ModelScope 中转（推荐）：5090-3 上 modelscope login（用户的 token）后直接上传，dsw-1 下载、做 tar
/data/robodojo-runs/ms-venv/bin/python scripts/datagen/upload.py --dataset lerobot/$N --name $N check|upload|verify
# dsw-1:
modelscope download --dataset ChongZheng/$N --local_dir /root/bp-v2/$N   # 再按 sha256.json 逐个核对
# b. ssh 直拉（链路恢复时）：dsw-1 上
python3 pull_dataset.py pull --src 5090_34143:$R/lerobot/$N --dst /root/bp-v2/$N \
  --ssh-config /mnt/workspace/wanghao/ssh_config
# 两条路最后都是：tar 写到 OSS，边写边算 sha256，再读回核对
python3 pull_dataset.py tar --dataset /root/bp-v2/$N --out /mnt/data/chongzheng/openwam_g1/data
```

登记和平台数据集：

1. `scripts/datagen/registry.json` 加 `g1d_pour_beans_plus_v2_505`，按 `g1d_pour_beans_plus_1000` 的字段写；`expert` 写 `g1d_pour_beans_plus@v3`（sidecar 里 `expert` 是 null，采集时没带 `--expert`，代码 `ad0ae5b` 就是 v3 的 commit），`acceptance` 写 `plus_v2`（最后 90 帧豆子在 B、双杯回正、右夹爪张开），`published` 写 OSS tar 的大小 / sha256 和 ModelScope revision。
2. PR 合并后 `r2s deploy <sha>`（平台的组成只认运行中 release 的 registry）。
3. 经 `Aliyun` 的 `127.0.0.1:10081`（`ssh -f -N -L 10081:127.0.0.1:10081 Aliyun`，管理员写 key）：
   `POST /api/simdataset-fork {"id":"beans_plus@v1"}` 得到草稿 `beans_plus@v2`，再
   `PUT /api/items?kind=simdataset&id=beans_plus@v2`，`parts` 二选一：`[g1d_pour_beans_plus_1000, g1d_pour_beans_plus_v2_505]`（与训练 (2) 一致）或 `[g1d_pour_beans_plus_v2_505]`。

11-10 已验证（`5090-3:/data/robodojo-runs/bp-v2-exporttest-20261110/`）：OBS 上两个 batch 各 3 条（办公室、深圳）`export.py` 6/6 读回、4760 帧，`audit.py` validated（plus_v2 重算通过、布局不重复），OpenWAM `convert_bucket(sim16)` 6 条全保留，`qc_publish.py` 出 18 个 mp4（只写本地）。当时 OBS 上的 270 条合格经 `cap_runs.py` 分到 17 个 run（各 folder 都未满），`export.select` 一次取 270 条通过 SAME 字段一致性检查。

## B. 第二次训练（从 Plus 6k 热启动）

`g1d_train_dlc.py --init` 现在可以直接给 `checkpoint_step_*.safetensors`：只拉这一个文件和同目录的 config、normalization stats、tokenizer（一个 run 目录有 6 个 24.8 GB 的 checkpoint）。OpenWAM `fba9ed1` 的 `training.finetune_ckpt_path` 只载权重：步数从 0 开始、优化器和学习率曲线重新来（旧作业没开 `save_full_states_for_resume`，没法真正续训）。

| checkpoint | OSS 路径（`/mnt/data/chongzheng/openwam_g1/dlc/`） | sha256 |
| :-- | :-- | :-- |
| Plus 6k | `g1d_pour_beans_plus_1000-20261105T142800/out/2026-11-05_21-49-09/checkpoint_step_6000.safetensors` | `5ca4eb64…` |
| Narrow 6k | `g1d_pour_beans_plus_narrow_1000-20261107T010640/out/2026-11-07_03-50-07/checkpoint_step_6000.safetensors` | `1e40f253…` |

OBS 副本 `/obs/Employee/chongzheng/ckpts/openwam_g1d_pour_beans_plus{,_narrow}_1000_step6000/`（`ckpts/step6000` 是 mid-train 的，不是这两个）。

在 `dsw-1` 用本分支的 `g1d_train_dlc.py` + `rsi_train.py`（11-10 放在 `/root/bp-v2-prep/submit/`，已干跑确认 `init_found` 和 worker 参数）：

```bash
D=/mnt/data/chongzheng/openwam_g1/data
I=/mnt/data/chongzheng/openwam_g1/dlc/g1d_pour_beans_plus_1000-20261105T142800/out/2026-11-05_21-49-09/checkpoint_step_6000.safetensors
W=/mnt/data/chongzheng/openwam_g1/code/owam_g1dsim_fba9ed1
# (2) 推荐：v1 1000 + v2 505 混合，约 1.03M 帧（v2 约 37%），4000 步 ≈ 1 epoch，约 3.1 h
python3 g1d_train_dlc.py submit --name g1d_pour_beans_plus_v1v2_ft4k --init $I --openwam $W \
  --dataset $D/g1d_pour_beans_plus_1000.tar --dataset $D/g1d_pour_beans_plus_v2_505.tar \
  --nodes 4 --steps 4000 --save-steps 1000 --lr 5e-5 --warmup-ratio 0.05 --lr-min-ratio 0.02 --no-wait
# (1) 只用 v2 505，约 0.39M 帧，2000 步 ≈ 1.3 epoch，约 1.6 h；可能忘掉 v1 覆盖的布局
python3 g1d_train_dlc.py submit --name g1d_pour_beans_plus_v2_ft2k --init $I --openwam $W \
  --dataset $D/g1d_pour_beans_plus_v2_505.tar \
  --nodes 4 --steps 2000 --save-steps 500 --lr 3e-5 --warmup-ratio 0.05 --lr-min-ratio 0.03 --no-wait
```

两份数据按帧数比例采样（OpenWAM 的 g1d_self reader 没有权重），`val_every: 10` 留出约 10% 的 Episode；归一化用 mid-train 的统计量（各 run 相同）。v1 的结尾是 v2 结尾（多 90 帧保持）的前缀，混训不冲突。对照做法：从 mid-train `ckpts/step20000` 在混合数据上训 8–9k 步。
