# 公开数据集巡检协议 v1.5（/mnt/data/datasets → 数据平台）

巡检 agent 定时把 `/mnt/data/datasets` 里新下载的公开数据集扫成统计并写进平台盘点。平台数据后端（`dsw-1` 的
`BanzhiFlywheelWeb/data_service.py`）每分钟最多读一次 `_stats/*/summary.json` 和 `_stats/_patrol/latest.json`，
经 `/api/datasets/status` 给数据集管理员（页面不再显示扫描进度卡片）；盘点文件被替换后，开着的页面半分钟内自动重读清单。统计口径以
`BanzhiFlywheelWeb/DATASET_INVENTORY.md` 为准。

## 0. 角色与边界
- 在 `dsw-1` 上跑（挂着同一个 OSS 的 `/mnt/data`，数据后端也在这台）。
- 数据集目录只读。只写 `/mnt/data/datasets/_stats/`（扫描结果、日志、巡检状态、登记文件里第 4、5 节的字段）、盘点文件（只按第 2 节第 5 步原子替换），
  以及经平台 API 补元数据（只按第 5 节）。
- 禁止：在数据集目录里写、移、删；解压落盘；改平台代码、直接改平台数据库（管理员的修改在库里）、`5090-2`；重启 `data_service`；
  改已有组的 `id`；OSS 并发读写超过 5（所有 `ds_scan.py` 读进程加 `QC.md` 的 `ds_qc.py` 合计 ≤ 3，留 2 个给写结果）：
  `ossfs2` 跑在 8 GB 内存上限的容器里，读得多就被 OOM 杀掉、整个挂载断开（11-09 两次）。

## 1. 下载方约定
- 一个数据集一个目录：`/mnt/data/datasets/<名称>` 或 `/mnt/data/datasets/<机构>/<名称>`。
- 开始下载时写 `/mnt/data/datasets/_stats/_incoming/<id>.json`，下完把 `status` 改成 `ready`：

  ```json
  {"id": "agibot-world-2026", "path": "/mnt/data/datasets/AgiBot/AgiBotWorld2026",
   "name": "AgiBotWorld2026", "url": "https://...", "source": "real",
   "layout": "archive", "status": "downloading", "by": "<人或agent>", "updated": "2026-11-04T10:45+08:00", "note": ""}
  ```

  - `id`：`[a-z0-9][a-z0-9-]{0,63}`，定了不改，全目录唯一；没有 `group_id` 时也是新建盘点组的 `id`，不能和已有组重复。
  - `name`：和盘点组 `name` 完全一致（`ds_apply.py` 按 `name` 匹配）；新数据集自己取，之后不改，不含 `/` 和 `@`。
  - 可选 `version`、`group_id`：一个组下有多个目录时（如 `EWAM-Tac` 的各子集），每个目录一个登记文件，`name` 相同，
    `version` 是版本名，`group_id` 是组 `id`（缺省用 `id`）。扫描名用 `<name>@<version>`，统计就写进那个版本。
  - `source`：`real|sim|ego|mixed|asset|unknown`；`layout`：`lerobot|parquet|hdf5|mcap|bag|mp4|archive|unknown`。
  - `status`：`downloading|ready|updating`；追加下载时先改回 `updating`，下完再 `ready`。
- 协议之前就在的目录补登记（2026-11-04 起，`by` 是 `backfill-…`）：`"existing": true`，`name` 是盘点组名，可选 `version`
  （盘点里的版本名，目录只对应组里的一个版本时）；`url`、`source`、`layout` 可省（盘点里有）。`existing` 的目录已经计入盘点，
  记 `scanned`，不自动重扫；要重扫由人在登记文件里加 `"rescan": true`（见第 2 节第 4 步）。
- 可选 `scan`：`ds_scan.py` 在扫描名之后的参数，原样使用，如 `["archive", "<path>/benchmark1_0_compressed/*/*.tar.gz.part-*"]`
  或 `["dir", "hdf5", "<path>/generated"]`；目录里只有一部分算这个数据集、或格式猜不准时由人写。
- `"status": "ignored"`：不是数据集（团队的转换产物、特征缓存、坏副本等），`note` 写原因；巡检不列出、不扫。
- 机构目录（下面是多个数据集）不登记，只登记它下面的数据集目录。

## 2. 每轮巡检（每天一轮）
1. **加锁**：`mkdir _stats/_patrol/lock`，失败就退出本轮；锁超过 6 小时只报告，不强删。
2. **预检**：`ls /mnt/data/datasets/_stats >/dev/null`（挂载断开后 `mountpoint` 仍然成功）；数正在跑的 `ds_scan.py` 和它们的
   `DS_SCAN_WORKERS`、`ds_qc.py` 和它的 `DS_QC_WORKERS`，算剩余读进程额度；
   从 `ps` 里 `data_service.py` 的命令行取 `--inventory` 和 `--stats` 的实际路径。
3. **发现**：只列第一、二层（不递归，不在 ossfs 上 `du`），和 `_incoming/*.json`、盘点各组对比，每个目录定一个状态（第 3 节）。
   没有登记文件的目录只报告，不扫。
   - 目录和登记文件按 `path` 对应，不再拿目录名猜盘点组。`existing` 的记 `scanned`（`_stats/<name>/summary.json` 存在且没完成的记 `scanning`），`ignored` 的不列出。
   - 机构目录（如 `AgiBot/`、`InternRobotics/`）本身不是数据集，不列出；只看它下面第二层的数据集目录。
   - 没有登记文件的目录是 `unregistered`。
4. **排队扫描**（每轮最多新起 1 个扫描，额度不够留到下一轮）：
   - 扫描名 `<name>`：登记文件的 `name`，有 `version` 时用 `<name>@<version>`。
   - 顺序：停掉的扫描（见下）→ 新的 `ready` 登记 → `existing` 且 `"rescan": true`、`_stats/<扫描名>/summary.json` 不存在的
     （按登记里的 `priority` 从小到大，缺省 100）。重扫完成后 `summary.json` 在，就不再排；`rescan` 字段不用改回。
     `rescan` 可以由巡检自己加，规则见第 4 节。
   - 登记里有 `scan` 就用 `ds_scan.py <scan[0]> <扫描名> <scan[1:]...>`；否则按 `layout` 或特征文件选 `ds_scan.py dir <name> <hdf5|mcap|bag|mp4|parquet> <path>`（LeRobot 用 `parquet`），
     压缩包或分片用 `ds_scan.py archive <name> "<path>/**/*.tar*"`；判断不了标 `needs_human`。
   - 命令按下面格式写进 `_stats/_logs/patrol_queue.sh`，输出到 `_stats/_logs/patrol_<date>.log`（`ds_report.py` 靠这两处判断完成）：

     ```sh
     s() { echo "### $(date +%T) start $*"; nice -n 10 python3 ds_scan.py "$@"; echo "### $(date +%T) end $2"; }
     s dir <name> parquet <path>
     ```

     扫描名、路径、glob 都加引号（盘点组名里可能有空格和括号，如 `"RoboMIND (v1.0)"`）。

   - `cd /root && DS_SCAN_WORKERS=<≤剩余额度> nohup sh /mnt/data/datasets/_stats/_logs/patrol_queue.sh >> /mnt/data/datasets/_stats/_logs/patrol_<date>.log 2>&1 &`
   - 用 `/root/ds_scan.py`、`ds_report.py`、`ds_apply.py`，与 `main` 的 `scripts/datasets/` 一致，不一致先停下报告。
     同一数据集已有扫描在跑就不重复起；重跑会跳过已完成的单元。
   - **停掉的扫描重新排队**：`summary.json` 没完成、`ps` 里又没有它的 `ds_scan.py`（机器重启、进程被杀都会这样），就按原命令重新排队，
     优先于新数据集。同一数据集一天最多重排 2 次；第二遍后仍有 `.failed` 单元或进度不动，记 `needs_human` 并写进 `alerts`。
5. **汇总并写盘点**（有扫描结束、`summary.json` 变了或有新的 `ready` 登记时，每轮最多一次）：
   1. `python3 /root/ds_report.py <name>...`。
   2. `cp <INVENTORY> /root/ds_before.json && python3 /root/ds_apply.py /root/ds_before.json <STATS> /root/ds_new.json /mnt/data/datasets/_stats/_incoming`
      （第 4 个参数让它先给盘点里没有的 `ready` 登记建组和版本，数值留空、`state`「已下载」；不要手改盘点 JSON。
      不在 huggingface.co / modelscope.cn 的链接页面不收，会写进版本备注。）
   3. `node BanzhiFlywheelWeb/test_dataset_catalog.cjs /root/ds_new.json`（`dsw-1` 没有 node 就拷到有 node 的机器上校验）。不通过不替换，报告。
   4. `cp <INVENTORY> <INVENTORY>.bak-$(date +%Y%m%d-%H%M%S) && cp /root/ds_new.json <INVENTORY>.tmp && mv <INVENTORY>.tmp <INVENTORY>`
6. **报告**：写 `_stats/_patrol/latest.json`（第 3 节；先写 `latest.json.tmp` 再 `mv`），在 `_stats/_patrol/patrol.log` 追加一行摘要。
   每轮另做第 4 节（实测缺口）和第 5 节（元数据补全）。
7. **解锁**：`rmdir _stats/_patrol/lock`。

## 3. 巡检报告 `_stats/_patrol/latest.json`
每轮都写，即使没有变化：`/api/datasets/status` 的 `patrol.updated` 是它的修改时间，超过 26 小时没更新说明巡检停了。

```json
{"schema": 1, "at": "2026-11-04T10:30:00+08:00",
 "datasets": [
   {"name": "AgiBotWorld2026", "path": "/mnt/data/datasets/AgiBot/AgiBotWorld2026", "state": "scanning", "note": "120/300 单元"},
   {"name": "", "path": "/mnt/data/datasets/foo", "state": "unregistered", "note": "没有 _incoming 登记文件"}],
 "inventory": {"replaced": true, "backup": "dataset_inventory.json.bak-20261104-103000"},
 "alerts": ["RoboFAC-dataset 第二遍后仍有 3 个 .failed 单元"],
 "gaps": [{"name": "BiPlay", "missing": "both", "reason": "unsupported", "note": "RLDS tfrecord，ds_scan.py 不支持"}]}
```

- `datasets`：列出巡检关心的每个目录，`state` 只能是下面之一（其他值页面不显示）：

  | `state` | 含义 | 页面 |
  | :-- | :-- | :-- |
  | `unregistered` | 有目录，没有登记文件 | 逐条列出 |
  | `downloading` | 登记为 `downloading` / `updating` | 计数 |
  | `queued` | 已 `ready`，等扫描额度 | 计数 |
  | `scanning` | 扫描在跑 | 计数 |
  | `scanned` | 扫完并已写进盘点 | 计数 |
  | `needs_human` | 判断不了格式等，要人处理 | 逐条列出 |
  | `missing` | 盘点或登记里有，目录不在了 | 逐条列出 |

- `alerts`：要人看的事，一条一句话：第二遍后仍有 `.failed` 单元、扫描 20 分钟没有新输出、盘点校验失败、读进程超额、`/mnt/data` 掉挂载、锁超过 6 小时。
- `gaps`：缺本地实测的盘点组（第 4 节），每轮重算。
- 页面只读 `at`、`datasets`、`alerts`、`gaps` 四个字段，其余字段（预检结果、脚本校验等）可以照写，页面不显示；`note`、`alerts` 里不写服务器名、密钥、内部连接信息（页面对所有登录用户可见）。字符串超过 300 字会被截断，逐条列出的最多 50 条、`alerts` 最多 20 条、`gaps` 最多 200 条。

## 4. 实测缺口（每天一次）
盘点组里所有版本的 `episodes` 都是 null 算缺 Episode，所有版本的 `hours` 都是 null 算缺时长。每个缺口写一条 `gaps`：
`missing` 是 `episodes|hours|both`，`reason` 只能是下面之一，`note` 一句话写依据（格式、文件名、帧率在哪找过）：

| `reason` | 判断 | 巡检做什么 |
| :-- | :-- | :-- |
| `not_downloaded` | 没有登记文件指向它，或登记目录里没有数据文件（只有 README / 标注） | 只报告 |
| `queued` / `scanning` | 已加 `rescan` 或新登记、等额度 / 扫描在跑 | 只报告 |
| `unsupported` | 有数据，但不是 `ds_scan.py` 读得了的格式（RLDS tfrecord、npz、自定义二进制等） | 只报告 |
| `no_fps` | 条数已知，缺时长，数据里找不到帧率或时间戳 | 只报告 |
| `not_trajectory` | 导航、动捕、点跟踪、纯视频、资产：盘点口径本来不计条数 / 时长 | 只报告 |
| `needs_human` | 读得了但不该自动扫（见下），或扫过仍算不出 | 只报告 |

**自动加 `rescan`**：同时满足才加——缺 Episode；登记是 `existing`、没有 `summary.json`；在登记目录下往下看最多 4 层（`ls`，不递归遍历、不 `du`），
数据文件是 LeRobot / parquet、HDF5、mcap、bag，或这些格式的 tar / tar.gz（含分卷）；盘点里这组 `gb` 合计不超过 5000。
加的字段：`"rescan": true`、`"priority": 100`、`"rescan_by": "patrol"`，数据只在子目录里或目录里混着别的版本时写 `scan`（第 1 节）；
原文件先拷成 `_stats/_patrol/backup/<id>-<时间>.json` 再原子替换（写 `.tmp` 再 `mv`）。每天最多自动加 3 个。超过 5000 GB 的记 `needs_human`，
`note` 写体量和建议的 `scan`，由人决定。

## 5. 元数据补全（每天一次）
新组进盘点时只有名字、数据类型和版本链接；机构、简介、筛选标签、发布方声明的数字由巡检补，管理员之后可以在页面上改。

- **补哪些组**：盘点里没有 `templateId` 的组（页面内置目录之外的），且平台上这组的修改记录里还没有 `desc`。每天最多 10 组，新登记的优先。
- **怎么写**：用数据集管理员账号的写 key（`/root/.r2s/ds_patrol.env` 里的 `R2S_URL`、`R2S_API_KEY`，权限 600；key 不写进日志、报告和登记）。
  1. `GET $R2S_URL/api/items?kind=dataset`，找 `id` 等于组 `id` 的记录。
  2. 只补记录里没有的字段，记录里已有的字段（管理员写的）原样保留；`PUT $R2S_URL/api/items?kind=dataset&id=<组 id>`，body 是合并后的完整记录
     （PUT 整条替换，漏掉的字段会被清掉），去掉 `_` 开头的字段。
  3. 可写字段：`org`（≤80 字，发布机构）、`desc`（≤1000 字，中文，按数据集卡片 / 论文写：什么机器人、什么场景、什么任务、什么传感器）、`url`（主页，
     http(s)）、`f`（筛选标签，见下）。**不写** `episodes`、`hours`、`gb`、`name`、`note`、`custom`：数字只来自本地扫描或下面的 `declared`，
     写进修改记录会盖掉盘点合计。
  4. `f` 只用页面 `BanzhiFlywheelWeb/index.html` 里 `DS_FACETS` 的取值：`source`、`domain`、`space`、`form`、`manip`、`robot`、`skill`、`format`、`license`；
     不写 `local`、`platform`（页面自己算）。查不到的分类不写，不按名字猜；`robot` 没有对应本体就不写，多种本体写 `multi`；许可只认卡片上写明的。
- **发布方声明的数字**：盘点组没有 `declared` 时，查数据集卡片、`info.json`、论文，写进这组的登记文件（一组多个登记时写第一个）的 `declared`，
  第 2 节第 5 步的 `ds_apply.py` 会带进盘点，已有的不覆盖：

  ```json
  "declared": {"episodes": 6000, "hours": null, "qualifier": "超过", "unit": "trajectories", "scope": "whole dataset",
               "url": "https://arxiv.org/abs/2410.07864", "quote": "6K+ trajectories, and 3M+ frames", "checked": "2026-11-04"}
  ```

  `url`（https）和 `quote`（原文）必填，`episodes`、`hours` 至少一个；由别的数字推算的写进 `derived` 说明怎么算的；查不到就不写，不能估。
- 每补一组在 `patrol.log` 追加一行：组 `id`、写了哪些字段、依据链接。写失败（403、400）进 `alerts`，不重试第二次。
