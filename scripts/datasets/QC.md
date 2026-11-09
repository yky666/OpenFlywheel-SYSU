# 公开数据集转 LeRobot v3 与清洗协议 v1.0（数据清单 → 数据平台 · 质检）

数据清单（`dataset_inventory.json`，「数据平台 · 数据集」）里的公开数据集，逐个转成 LeRobot v3，再逐条 Episode 清洗。
执行者是 `dsw-1` 上的 agent，用 `scripts/datasets/ds_qc.py`；平台数据后端（`BanzhiFlywheelWeb/qc_lerobot.py`）只读它写的文件，
「数据平台 · 质检」以清单为主表显示每个数据集的转换和清洗进度，点进去看问题码和逐条结果。AgiBotWorld Alpha 由 H20 质检流水线
处理（`qc.py`），在主表里单列一行。

## 0. 角色与边界
- 在 `dsw-1` 上跑（`/mnt/data` 是 OSS，数据后端也在这台）。数据集目录和登记文件（`_stats/_incoming/`）只读。
- 只写 `/mnt/data/lerobot_v3/`（`DS_QC_ROOT`）和本地暂存 `/root/ds_qc_tmp/`（`DS_QC_TMP`）。
- 禁止：在数据集目录里写、移、删；解压落盘；改平台代码或数据库；重启 `data_service`。
- OSS 读进程和 `PATROL.md` 共用额度：`ds_qc.py` 用 `DS_QC_WORKERS`（默认 2）个读进程，加上在跑的 `ds_scan.py` 合计 ≤ 3。
  同一时间只跑一个 `ds_qc.py`。`/mnt/data` 的 `ossfs2` 跑在一个 8 GB 内存上限的容器里，挂载没设 `total_mem_limit`，
  读得多就被 OOM 杀掉、整个挂载断开（11-09 12:22 巡检扫描时、16:59 清洗 AgiBotWorld-Beta 时各一次）。
  断开后 `ds_qc.py next` 停下整个队列；没写完的「running」状态（记了 `pid`，进程不在了）下次自动重排。

## 1. 输出
```
/mnt/data/lerobot_v3/
  _status/<id>.json        每个登记一个：转换、清洗两个阶段的状态（平台读这个）
  _qc/<id>/summary.json     本次清洗的规则、阈值、问题码计数、关节量程 profile、代码 SHA-256
  _qc/<id>/results.sqlite   episodes(subset, episode_index, status, codes, frames, task, metrics)
  <id>/[<子集>/]            v2.1 转出的 v3 数据集；原生 v3 不复制，就在源目录读
```
- `<id>` 是登记文件的 `id`。平台按登记的 `name`（= 盘点组名）把它放进清单的那一行，一组有多个登记时页面上可切换。
- 登记目录本身有 `meta/info.json` 是一个数据集；没有、但下一层的子目录有（AgiBotWorld-Beta-lerobotv3、AtomBench 这类按任务分目录的），
  每个子目录是一个子集，结果里 `subset` 是子目录名，每个子集按自己的量程判定。
- 状态和结果文件都先写好再整体替换（`.tmp` → `rename`，SQLite 在本地建好再拷），读的人看不到半个文件。

## 2. 转换（`ds_qc.py convert <id>`）
| 源 | 做法 | `convert.state` |
| :-- | :-- | :-- |
| LeRobot v3.0 | 不复制，记录源目录 | `native` |
| LeRobot v2.1 | lerobot 官方 `convert_dataset_v21_to_v30` 的各步（只读源、只写新目录），在本地暂存建好再拷到 `lerobot_v3/<id>/`；源超过 200 GB 不转 | `converted` |
| 其他版本、非 LeRobot（HDF5、RLDS、mcap、原始 H5+mp4……） | 不转，等专用转换器 | `unsupported` |
| 登记还在 `downloading` / `updating` | 不转 | `waiting` |

转换失败（`failed`）写原因，不重试第二次，进报告。

## 3. 清洗（`ds_qc.py clean <id> [--video auto|full|off]`）
规则是 H20 质检流水线（AgiBotWorld Alpha）的通用部分，问题码沿用它的编号；时间阈值按数据集帧率换算（帧间隔 T = 1/fps）。
数据集专属的规则（AgiBot 的动作方向一致性 10008、10014 等）以后按数据集加插件，不进通用规则。

| 问题码 | 判定 | 拒绝 |
| :-- | :-- | :-- |
| 10003 | 数据文件读不出来 | 是 |
| 10004 | 缺 `timestamp` / `frame_index` / `episode_index` / `index`，或向量形状和 `info.json` 不符 | 是 |
| 10005 | 帧数和 episodes 元数据不符、`frame_index` / `index` 不连续、时间戳不递增 | 是 |
| 10006 | 视频解码出错 | 是 |
| 10009 | 关节跳变行 ≤ 10（短时） | 只记录 |
| 10010 | 关节跳变行 > 10（持续） | 是 |
| 10011 | 越界状态行 ≥ max(3, ⌈1% × 帧数⌉)，范围 q1 − 量程 到 q99 + 量程 | 是 |
| 10013 | 数值字段含 NaN / Inf | 是 |
| 10015 | 有间隔落在 [1.5T, 1.8T] | 是 |
| 10016 | 有间隔落在 (1.8T, 2.1T]（疑似单帧缺口） | 只记录 |
| 10017 | 有间隔 > 2.1T | 是 |
| 10018 | 超出 ±3% T 的间隔数 / 帧数 ≥ 1% | 是 |
| 10019 | 某视角解码帧数少于数据行数 | 是 |
| 10020 | 某视角解码帧数多于数据行数 | 只记录 |
| 10022 | 黑帧（≥ 98% 像素亮度 ≤ 32）连续 ≥ 3 帧或占比 ≥ 1% | 是 |

- **关节跳变**：查 `observation.state`（没有就查 `action`）的二阶差分。门槛取「量程 × 2%」和「该维全数据集二阶差分 p99 × 4」中的较大者，
  只抓本数据集里的离群；开合类维度（90% 的值落在量程两端，如夹爪）不查。和 H20 不同：H20 只用量程 × 2%，公开遥操作数据普遍有零星
  卡顿追帧，这样会拒掉九成以上（anubis_bimanual2 实测 96%），所以短时跳变只记录。
- **视频**：`auto`（默认）在全部视角总帧数 ≤ 5000 万时逐帧解码，否则不解码，页面标「视频未解码」；`full` / `off` 强制。
  解码约 560 帧/秒/进程（640×480 AV1）。深度视角（单通道或名字带 depth）只查帧数，不查黑帧：0 是无效深度，不是黑屏。
- 改了规则或阈值就改 `ds_qc.py`，结果里记着代码 SHA-256；旧结果不自动重算，要重算的数据集由人指定（`run <id>`）。

## 4. 每轮（每天一轮，排在巡检之后）
1. **加锁**：`mkdir /mnt/data/lerobot_v3/_lock`，失败就退出；锁超过 24 小时只报告，不强删。
2. **预检**：`ls /mnt/data/datasets/_stats /mnt/data/lerobot_v3 >/dev/null`（断开后 `mountpoint` 仍然成功，要真读一次）；
   `dmesg -T | grep 'ossfs2 invoked oom-killer'` 有今天的记录就写进报告；数在跑的 `ds_scan.py` 读进程，
   算出 `DS_QC_WORKERS`（≤ 3 − 扫描读进程，至少 1，不够就跳过本轮）；
   `/root/ds_qc.py` 和 `main` 的 `scripts/datasets/ds_qc.py` 一致，不一致先停下报告；`df -h /root`，本地剩余 < 250 GB 时不转 v2.1。
3. **执行**：

   ```sh
   mkdir -p /mnt/data/lerobot_v3/_logs && cd /root
   DS_QC_WORKERS=<n> nohup sh -c 'nice -n 10 python3 ds_qc.py next --max 3; rmdir /mnt/data/lerobot_v3/_lock' \
     >> /mnt/data/lerobot_v3/_logs/qc_$(date +%Y%m%d).log 2>&1 &
   ```


   `next` 按登记文件名排序，选「从没做过、上次失败、或源 `info.json` 变了」的 `ready` 登记；`unsupported` 的源没变就不再试。
   要优先某个数据集：`python3 ds_qc.py run <id>`。
4. **报告**：`python3 ds_qc.py status` 的输出追加到 `/mnt/data/lerobot_v3/_logs/qc.log`；`failed`、清洗拒绝率 > 50%、文件读取错误写进
   `PATROL.md` 第 3 节巡检报告的 `alerts`（一条一句话，不写服务器名和内部路径以外的连接信息）。
5. **解锁**：第 3 步的命令结束时自己 `rmdir` 锁；没起任务就在本轮末尾 `rmdir`。

## 5. 待办（不在 v1.0 里）
- AgiBotWorld-Alpha 原始 H5 + mp4 → LeRobot v3 的专用转换器（源在 `dsw-share1`），转完接本协议的清洗；H20 的结果保留对照。
- HDF5、RLDS 等格式的转换器，逐个加；每加一种，`convert` 多一种 `from`。
- 人工复核：现在只有 H20 结果可以复核，清单数据集的复核以后加。
