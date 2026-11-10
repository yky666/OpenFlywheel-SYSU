# 倒豆子 Plus v2：发布 505 条和第二次 DLC 训练（2026-11-10 定案，采满后按「执行清单」做）

第二批按配方 `scripts/datagen/recipes/g1d_pour_beans_plus_r1_500.json` 采集（插件 `g1d_pour_beans_plus_v2`，验收 `plus_v2`，专家 `g1d_pour_beans_plus@v3` = `ad0ae5b`，平台轮次 `g1d_pour_beans_plus-r3`），原始数据在 OBS `raw/bp-r1-20261109/<host>/batch/<scene>_<unit>/`（`<host>` 有 `ecs-5090-cb2-0028/0030/0032/0035-0003` 和 Slurm 的 `slurm-ecs-5090-cb2-0035`；`0032` 是 `5090-4`）。本文是采满 505 条之后的发布和训练步骤，第一批（`g1d_pour_beans_plus_1000`）的做法见 `scripts/datagen/SKILL.md` 和 registry 条目。以下命令都**还没执行**。

用户 11-10 的决定：

- 数据集 `g1d_pour_beans_plus_v2_505`（条数和配方 folder target 之和一致；不用 `r1`，平台轮次是 r3）；平台 `beans_plus@v2` = v1 `g1d_pour_beans_plus_1000` + v2。
- 训练用下文方案 (2)：v1 1000 + v2 505 混合，从 Plus 6k 热启动，4000 步，lr 5e-5 / warmup 0.05 / min ratio 0.02，4 × 8 卡；不等 20kdecay3k 的评测。
- 导出、审计、质检视频和上传 ModelScope 都在 Slurm 集群上做（补采的数据也在集群上产出，原始数据不必再搬到 `5090-3`）；`dsw-1` 从私有 dataset 仓 `ChongZheng/g1d_pour_beans_plus_v2_505` 多路下载后写 OSS tar。`5090-3` 和 ssh 直拉是备用（见「传输实测」）。

## 执行清单（采满 505 条、OBS 同步完之后）

每步的细节在后面各节。都没执行过的是第 1 步以后的整批命令；各步用到的脚本、环境、密钥、登录 11-10 都已就绪并试过。

1. **确认采满**：在 `5090-10` 上 `cap_runs.py` 干跑（第 2 步作业的第一步也会做，短缺就退出）：
   ```bash
   cd ~/bp-v2/repo && PYTHONPATH=$PWD:$PWD/XPolicyLab ~/envs/robodojo-export/bin/python scripts/datagen/cap_runs.py \
     --units ~/bp-r1/data/robodojo-runs/bp-r1-slurm/units_all.json --root /obs/Employee/chongzheng/raw/bp-r1-20261109 \
     --out ~/bp-v2/dryrun-$(date +%H%M)   # 打印每个 folder 的 n/target，total 505/505 且退出码 0 才往下
   ```
2. **Slurm CPU 作业：cap_runs → export → audit → 质检视频**（约 2.5 h，`~/bp-v2/repo` 先换成合并后 `main` 的 `git archive`，见下节）：
   ```bash
   cd ~/bp-v2/repo && sbatch --export=ALL,N=g1d_pour_beans_plus_v2_505,UNITS=$HOME/bp-r1/data/robodojo-runs/bp-r1-slurm/units_all.json,ROOT=/obs/Employee/chongzheng/raw/bp-r1-20261109,EPISODES=505,OUT=$HOME/bp-v2/release,ROUND=g1d_pour_beans_plus-r3 \
     -o $HOME/bp-v2/jobs/release.%j.log scripts/datagen/export_release.sbatch
   ```
   日志最后一行应是 `validated`。
3. **上传 ModelScope（集群，约 11 min）+ OBS 终版**：
   ```bash
   cd ~/bp-v2/repo; R=~/bp-v2/release/lerobot/g1d_pour_beans_plus_v2_505
   ~/envs/modelscope/bin/python scripts/datagen/upload.py --dataset $R --name g1d_pour_beans_plus_v2_505 upload
   ~/envs/modelscope/bin/python scripts/datagen/upload.py --dataset $R --name g1d_pour_beans_plus_v2_505 verify
   cp -a $R /obs/Employee/chongzheng/datasets/g1d_pour_beans_plus_v2_505
   ```
4. **`dsw-1` 下载并写 OSS tar**（约 15 min）：
   ```bash
   N=g1d_pour_beans_plus_v2_505
   /root/ms-venv/bin/modelscope download --repo-type dataset ChongZheng/$N --local-dir /root/bp-v2/$N --max-workers 16
   python3 /root/bp-v2-prep/pull_dataset.py tar --dataset /root/bp-v2/$N --out /mnt/data/chongzheng/openwam_g1/data
   ```
   `tar` 先按 `sha256.json` 逐个核对（不一致就拒绝），只打包清单里的文件（下载留下的 `.gitattributes`、缓存不进 tar），写完读回比 sha256，打印大小和 sha256 给 registry。
5. **提交 DLC 训练**（方案 2，`dsw-1:/root/bp-v2-prep/submit/` 换成合并后 `main` 的 `g1d_train_dlc.py` + `rsi_train.py`）：命令见「B」。配额 `quotajz7caynwy4i` 11-10 同时跑着两个 4 × 8（Plus / Narrow 20kdecay3k，12:00 时 Plus 17269/20000 步，约 14:10 结束；Narrow 11971/20000，约 18:45 结束），第三个会排队。数据就绪预计在 Plus 结束之后，所以 tar 写完直接 `--no-wait` 提交，排到 Plus 腾出的位置；不取消、不降级 Narrow。提交后用 `aliyun GetJob` 看状态（`dsw-1` 上 `python3 -c "import g1d_train_dlc as g; print(g.aliyun('GetJob', JobId='<id>')['Status'])"`）。
6. **登记和平台**：`registry.json` 加条目（status `released`，数字取自 `final_validation.json`、`tar` 的输出和 `upload.py` 的 release 信息）、HANDOFF，PR 合并后 `r2s deploy`；质检视频 `r2s publish`；r3 的 `result.json`；`beans_plus@v2` fork + PUT（见「登记和平台数据集」）。

registry 条目现在不加：`registry.json` 每条是一份已经存在的数据（`about`：what it is, how it was made, where it lives），必填 `episodes`、`location` 等真实值，状态只有 `released | superseded | incomplete`，`incomplete` 用于导出了但没发布的数据；平台 `sim_datasets.parts()` 会把每条列成可选组成。导出前没有真实条数、帧数、位置和哈希，占位会被当成一份数据，所以等第 2–4 步有了数字再一次加成 `released`。

## A. 发布

### 在 Slurm 集群上（主路线）

登录机 `5090-10`（`ssh -p 34152 chongzheng@116.63.180.90`），家目录 `/shared/home/chongzheng` 是 NFS，计算节点同一份；`/obs` 在每个节点上都挂着。都是 CPU 作业（`#SBATCH -p gpu` 不带 `--gres`，`-c 16 --mem 64G`，带 `-t`），不占卡，也不经过 Isaac 渲染：`qc_publish.py` 只把 HDF5 里录好的 JPEG 帧用 PyAV / ffmpeg 编成 mp4。

- 导出环境 `/shared/home/chongzheng/envs/robodojo-export`：Python 3.11（`~/bp-r1/root/miniconda3/envs/RoboDojo` 的解释器建的 venv），lerobot 0.4.4、torch 2.7.0+cpu，其余版本照 `5090-3` 的 `robodojo-lerobot`（`~/envs/robodojo-export-reqs.txt`；lerobot 用 `--no-deps` 装，避开要编译的 `evdev` / `pynput`），加 scipy、matplotlib、pyyaml 给 `audit.py`。
- 上传环境 `/shared/home/chongzheng/envs/modelscope`（系统 Python 3.10，modelscope 1.40.3）。登录一次，凭据在 NFS 家目录的 `~/.modelscope/`，计算节点共用：

  ```bash
  read -rs T && ~/envs/modelscope/bin/modelscope login --token "$T"; unset T
  ~/envs/modelscope/bin/python ~/bp-v2/jobs/ms_whoami.py   # 应打印 user ChongZheng（11-10 10:17 已登录）
  ```

- 代码：`~/bp-v2/repo`（本分支 `git archive` 的 scripts / env / env_cfg / utils / task + XPolicyLab `53c5da5`），`export.py` 会在 `repo/data/<name>` 建临时目录，重跑前删掉。
- 11-10 测试作业 `~/bp-v2/jobs/exporttest6.sbatch`（job 234，`ecs-5090-cb2-0035-0002`，16 CPU，1 分 40 秒，峰值内存 8.9 GB）：和 `5090-3` 同样 6 条，export 6/6 读回（4760 帧，83 s），`audit.py` validated（8 s），`qc_publish.py` 18 个 mp4（8 s）。与 `5090-3` 的导出逐文件比：数据 parquet、3 个 mp4、meta 和 episodes 完全相同；`meta/stats.json`、`validation_raw.json` 只是数值格式 / 末位浮点不同，`layouts.csv`、`coverage.png` 也只差格式和绘图库版本。计算节点能访问 `modelscope.cn`（HTTP 302）。
- `cap_runs.py` 对 OBS 上的 270 条（23 个 batch）在计算节点上 72 s（`5090-3` 上 26 s），结果相同。
- 505 条按 6 条线性外推：export 约 2 h（每条约 14 s），audit、质检视频各约 10 min；没实测整批。

作业脚本 `scripts/datagen/export_release.sbatch`（入库，参数走 `--export`；`-c 16 --mem 64G -t 5:00:00`，`OUT` 已存在就拒绝），命令见「执行清单」第 2 步。11-10 12:0x 用 `folder_target` 都改成 2 的 units 文件（20 条）整套跑过一次（job 265，`ecs-5090-cb2-0035-0004`，5 分 28 秒、峰值 11.8 GB：cap_runs 4 s、export 288 s 即 14.4 s/条、audit 17 s、质检视频 18 s 共 60 个 mp4，validated，604 MB；505 条的 export 约 2 h）。集群上的代码换新：

```bash
# 本机，合并后：
git -C <RoboDojo> archive origin/main scripts env env_cfg utils task pyproject.toml | ssh 5090-slurm 'rm -rf ~/bp-v2/repo.new && mkdir ~/bp-v2/repo.new && tar -x -C ~/bp-v2/repo.new'
ssh 5090-slurm 'cp -a ~/bp-v2/repo/XPolicyLab ~/bp-v2/repo.new/ && echo <sha> > ~/bp-v2/repo.new/CODE_REVISION && mv ~/bp-v2/repo ~/bp-v2/repo.old && mv ~/bp-v2/repo.new ~/bp-v2/repo'
```


11-10 11:48 干跑：OBS 上 5 个 host 目录、41 个 batch，合格 299 条（`0035-0003` 223、`0028` 28、`0030` 25、`slurm-0035` 19、`0032` 4），全部 `ad0ae5b`、`dirty: null`，299 条的布局两两不同（在两台上都有回合的 10 个 unit 之间也没有重复）；`cap_runs.py` 收进 30 个 run（`<scene>_<unit>_<host>`），total 299/505，各 folder 都未满，按设计以退出码 1 结束。跨机重复布局按 `(env_cfg, layout_key)` 只收第一次（`test_datagen.py` 的 `test_cap_runs_keeps_each_folder_at_its_target`）。

资产核对：41 个 batch 的 `collection_config.json` 里 `asset_sha256` 合起来 279 个文件（`0032` 即 `5090-4` 的 batch 用到其中 112 个），同一路径在各 host 间没有不同的哈希，和 `5090-2:/data/robodojo-assets/Assets` 当前文件逐个比 279/279 相同；`asset_sha256` 为空的 5 个 batch（`0030`）一个回合都没有。

补采的 batch 若不在 OBS `raw/bp-r1-20261109/<host>/batch/` 下（例如还在 `~/bp-r1/data/robodojo-runs/bp-r1-slurm/` 里），`cap_runs.py --root` 指向它们所在的 `<host>/batch` 上一级，或先 `cp` 到 OBS 同样的布局。质检视频仍要送到 `5090-2` 再 `r2s publish`（集群到 `5090-2` 是内网：`rsync -a $R/qc_eval_result/ root@<5090-2 内网>:/data/robodojo-runs/bp-v2-release-<date>/qc_eval_result/`，或经本机中转）。

### 在 `5090-3` 上（备用）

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

送到 `dsw-1` 再写 OSS tar（DLC 从 OSS 读）。训练读的就是这个 LeRobot v3 目录的 tar：`g1d_train_dlc.py worker` 在每个 pod 上解开 tar，再自己做 OpenWAM 的 `convert_bucket(..., "sim16")`（EEF20 转换），不需要别的中间文件。

体积（6 条导出测试：原始 HDF5 178.6 MB/条，LeRobot 32.5 MB/条 = 40.9 KB/帧）：之前估的 15.5 GB 是 LeRobot。270 条合格共 206542 帧（765 帧/条），原始 46.3 GB、LeRobot 约 8.4 GB；505 条按同样帧长约 386k 帧，原始约 87 GB、LeRobot 约 15.8 GB。

两台机器都要 ChongZheng 账号的 ModelScope 登录（11-10 09:40：`dsw-1` 已登录 ChongZheng，`5090-3` 还没有；`5090-2` 上的登录是别人的账号 `liujzh`，不用）。环境已装：`5090-3:/data/robodojo-runs/ms-venv`、`dsw-1:/root/ms-venv`（modelscope 1.40.3）。登录（token 不进仓库、不进 shell 历史）：

```bash
read -rs T && /data/robodojo-runs/ms-venv/bin/modelscope login --token "$T"; unset T   # 5090-3
read -rs T && /root/ms-venv/bin/modelscope login --token "$T"; unset T                 # dsw-1
```

```bash
# 5090-3：upload.py 建私有仓（已存在就复用）、上传、逐文件核对 size / sha256
/data/robodojo-runs/ms-venv/bin/python scripts/datagen/upload.py --dataset lerobot/$N --name $N check
/data/robodojo-runs/ms-venv/bin/python scripts/datagen/upload.py --dataset lerobot/$N --name $N upload
/data/robodojo-runs/ms-venv/bin/python scripts/datagen/upload.py --dataset lerobot/$N --name $N verify
# dsw-1：下载；tar 先按 sha256.json 核对，再单流写 OSS tar 并读回核对
/root/ms-venv/bin/modelscope download --repo-type dataset ChongZheng/$N --local-dir /root/bp-v2/$N --max-workers 16
python3 pull_dataset.py tar --dataset /root/bp-v2/$N --out /mnt/data/chongzheng/openwam_g1/data
```

**预传**：不预传。导出在 505 条采齐后一次做（`cap_runs.py` 按 folder 截断，现在的 270 条不一定都在最终 505 条里：某个 folder 里排在前面的 unit 补采后，排在后面的已有回合可能被挤出）。LeRobot v3 本身能合并（lerobot 0.4.4 `lerobot.datasets.aggregate.aggregate_datasets` 重排 episode 编号、拼接 parquet / mp4、重写 meta），但合并后的文件和分批导出的文件不同，ModelScope 也按文件上传，先传的 270 条在合并后用不上；而且合并要在有原始 HDF5 的 5090 上做，`audit.py` 才能对最终数据集重算验收。如果一定要提前传，只能把 v2 拆成两份数据集（270 + 235 两个 tar，训练时两个都 `--dataset`），这就不是一个 `g1d_pour_beans_plus_v2_505` 了，需要另定。

### 传输实测（2026-11-10 09:10–09:50，1 GB 随机数据，测完已从两台机器和仓库删掉）

链路：`dsw-1` 直连 `116.63.180.90` 的公网端口，没有跳板或代理（`/mnt/workspace/wanghao/ssh_config` 也是直连）。慢在 `dsw-1` 出口（阿里云 VPC NAT，源地址在 39.105.x / 47.93.x 之间轮换）到华为 EIP 这一段：单条 TCP 拥塞窗口停在 10、持续重传，每条 40–200 KB/s；同一时刻本机从 `5090-3` 单流 13 MB/s、`dsw-1` 从华为云镜像 20 MB/s。`5090-3` 的 sshd `MaxStartups 10:30:100` 会丢掉成批的新连接，`pull_dataset.py` 每片带退避重试。

| 路线 | 实测 | 15.8 GB 预计 |
| :-- | :-- | :-- |
| ssh 单流（`aes128-gcm`） | 约 80 KB/s（凌晨 6–27 KB/s） | 不可用 |
| ssh dd 分段 16 / 48 / 96 路 | 2.9 / 5 / 6 MB/s；分到 `5090-3`、`5090-6` 两台合计不变 | — |
| `pull_dataset.py pull` 64 路 × 8 MB 片 | 1.07 GB / 374–378 s = 2.8–2.9 MB/s，sha256 一致 | 约 1.5 h |
| `pull_dataset.py pull` 128 路 × 4 MB 片 | 176 s = 6.1 MB/s，sha256 一致 | 约 45 min（链路波动时更长） |
| `dsw-1` → ModelScope 上传 | 27.8 MB/s | — |
| ModelScope → `dsw-1`，`snapshot_download` 单流 | 3.0 MB/s | 约 1.5 h |
| ModelScope → `dsw-1`，16 路 HTTP Range | 41.7 MB/s，sha256 一致 | 约 6.5 min |
| `5090-3` → ModelScope 上传 | 没测：`5090-3` 的 root 还没有 ModelScope 登录 | — |
| Slurm 集群 → ModelScope 上传（单流 `upload_file`，1 GB，测完已从仓库和磁盘删掉） | 登录机 24.9 MB/s；计算节点（job 239，`ecs-5090-cb2-0035-0002`）27.6 MB/s | 约 10–11 min（`upload_folder` 本身多文件并发，不需要另做分片） |

- 专用密钥 `dsw-1:/root/.ssh/bp_v2_transfer`，公钥（注释 `dsw-1 bp-v2 dataset pull (chongzheng 2026-11-10)`）追加在 `5090-3`、`5090-6` 的 `/root/.ssh/authorized_keys`（原文件备份为 `authorized_keys.bak-bpv2-20261110`），别名 `dsw-1:/root/.ssh/bp_v2_ssh_config`；保留未删。`dsw-1` 重建会丢 `/root`，到时重新生成并替换这两行。
- 再快的办法（没做，要用户同意）：在 `5090-3` 加载 `tcp_bbr`，只给 `dsw-1` 的出口网段配 `ip route ... congctl bbr`；这会改共用机器的内核模块和路由表。
- ModelScope 登录（09:40 查）：`dsw-1` 是 `ChongZheng`；`5090-3` 没有（`~/.modelscope/credentials` 只有 session）。私有仓 [ChongZheng/g1d_pour_beans_plus_v2_505](https://modelscope.cn/datasets/ChongZheng/g1d_pour_beans_plus_v2_505) 已建（`private: True`），测试文件已用 `delete_files` 删掉（只剩 `.gitattributes`、`README.md`；git 历史里的 LFS 对象 API 删不掉，删整个仓只能在网页上做）。`dsw-1` 系统 Python 的 modelscope 1.39.1 没有 `delete_files`，要用 `/root/ms-venv`（1.40.3）。下载用多路 Range（或 `modelscope download --max-workers`，LeRobot v3 的大文件单个约 500 MB，单流 3 MB/s 时最长一个要 3 min）。

端到端（采满 505 条之后，主路线，约 3 h 到数据就绪）：Slurm CPU 作业里 cap_runs + 导出 + 审计 + 质检视频约 2.5 h（按 6 条外推）→ 集群上传 ModelScope 约 11 min（实测 25–28 MB/s）+ `upload.py verify` → `dsw-1` 16 路下载约 7 min（41.7 MB/s）→ OSS tar 写入加读回核对约 5 min（v1 35 GB tar 的 sha256 读一遍 2 min）→ 提交训练（约 3.1 h，配额里另一个 4 × 8 作业结束后才会开始）。集群上传和 `dsw-1` 上传同一量级，不需要绕道；备用：`5090-3` 导出后 ssh 直拉 45 min–1.5 h，或集群导出后经 `5090-3` 上传（`5090-3` 要先登录 ModelScope，上传速度没测）。

各 LeRobot v3 文件在最终导出时都会重写（数据和视频按 chunk 拼接），所以 270 条的导出不能作为 505 条的增量；原始 HDF5 每条约 150–180 MB，比导出后大 5 倍，先传原始数据更慢。11-10 先把当前 270 条导出成 `g1d_pour_beans_plus_v2_pre270`（只是演练，不登记、不发布）拉到 `dsw-1:/root/bp-v2/`，用来提前发现导出 / 审计问题并实测整包传输。

登记和平台数据集：

1. `scripts/datagen/registry.json` 加 `g1d_pour_beans_plus_v2_505`，按 `g1d_pour_beans_plus_1000` 的字段写；`expert` 写 `g1d_pour_beans_plus@v3`（sidecar 里 `expert` 是 null，采集时没带 `--expert`，代码 `ad0ae5b` 就是 v3 的 commit），`acceptance` 写 `plus_v2`（最后 90 帧豆子在 B、双杯回正、右夹爪张开），`published` 写 OSS tar 的大小 / sha256 和 ModelScope revision。
2. PR 合并后 `r2s deploy <sha>`（平台的组成只认运行中 release 的 registry）。
3. 经 `Aliyun` 的 `127.0.0.1:10081`（`ssh -f -N -L 10081:127.0.0.1:10081 Aliyun`，管理员写 key）：
   `POST /api/simdataset-fork {"id":"beans_plus@v1"}` 得到草稿 `beans_plus@v2`，再
   `PUT /api/items?kind=simdataset&id=beans_plus@v2`，`parts` = `[g1d_pour_beans_plus_1000, g1d_pour_beans_plus_v2_505]`。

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
# (2) 采用：v1 1000 + v2 505 混合，约 1.03M 帧（v2 约 37%），4000 步 ≈ 1 epoch，约 3.1 h
python3 g1d_train_dlc.py submit --name g1d_pour_beans_plus_v1v2_ft4k --init $I --openwam $W \
  --dataset $D/g1d_pour_beans_plus_1000.tar --dataset $D/g1d_pour_beans_plus_v2_505.tar \
  --nodes 4 --steps 4000 --save-steps 1000 --lr 5e-5 --warmup-ratio 0.05 --lr-min-ratio 0.02 --no-wait
# (1) 未采用，备查：只用 v2 505，约 0.39M 帧，2000 步 ≈ 1.3 epoch，约 1.6 h；可能忘掉 v1 覆盖的布局
python3 g1d_train_dlc.py submit --name g1d_pour_beans_plus_v2_ft2k --init $I --openwam $W \
  --dataset $D/g1d_pour_beans_plus_v2_505.tar \
  --nodes 4 --steps 2000 --save-steps 500 --lr 3e-5 --warmup-ratio 0.05 --lr-min-ratio 0.03 --no-wait
```

两份数据按帧数比例采样（OpenWAM 的 g1d_self reader 没有权重），`val_every: 10` 留出约 10% 的 Episode；归一化用 mid-train 的统计量（各 run 相同）。v1 的结尾是 v2 结尾（多 90 帧保持）的前缀，混训不冲突。对照做法：从 mid-train `ckpts/step20000` 在混合数据上训 8–9k 步。
