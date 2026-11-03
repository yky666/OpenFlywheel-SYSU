# 长期资产库：dsw-1 存、网页审核、5090-2 同步

`5090-2` 是开发和仿真机器，经常有人改动，共享资产库 `/data/robodojo-assets/{Assets,sources}` 很容易被弄坏。改成：

```
建好资产的机器 ──asset_client.py submit（读写 key）──> 网关 ──> dsw-1 data_service.py ──> /mnt/workspace/r2s-assets（NAS）
                                                                                     └─ 每次入库后增量备份到 /mnt/data/r2s-assets（OSS）
仿真平台管理员 ──网页「资产 · 资产入库」审核──> 通过才发布为新版本
5090-2 ──r2s sync-assets（只读 key）──> /data/robodojo-assets/{Assets,sources}，再重新扫描
平台（server.py）只显示同步过来的已入库物体和布局
```

- **资产库**（`asset_store.py`）：文件按 SHA-256 存一份（`blobs/`，写完只读），每个版本是一份完整清单（`releases/<n>.json.gz`：路径 → 哈希和大小、软链接 → 目标），`releases/log.jsonl` 记谁在什么时候、按哪个提交发布、改了多少。旧版本一直在，资产库就是正本：`5090-2` 上弄坏了，同步一次就回到已审核的内容。
- **范围**是整个 `Assets/` 加 `sources/`：库里有绝对路径软链接指到 `/data/robodojo-assets/sources/`，所以 `5090-2` 上的路径不变。软链接原样保存；绝对链接只能指到 `/data/robodojo-assets/` 里面，悬空的链接只给警告。
- **提交**只能用 API key（读写），访客账号不行；网页上不能上传。提交只增加或替换文件和链接；删除在 `dsw-1` 上用命令行 `--remove`，同样是一个新版本。
- **审核**在网页「资产 · 资产入库」：列出改动、新增大小、渲染图和检查结果（父路径冲突、目录被文件替换、链接越界、坏 JSON 是错误，直接拒收；物体目录缺 `metadata.json` 或 USD 是警告）。仿真平台管理员（网页登录，不能用 key）通过就发布为下一个版本，驳回要写理由。通过时会重新检查一遍，因为期间可能有别的提交先入库。
- **同步**（`asset_client.py sync`，`5090-2` 上是 `r2s sync-assets`）：按大小和修改时间找出缺的和变了的文件（`--verify` 全部重算哈希），下载并校验 SHA-256，软链接按清单重设。被替换掉的本地文件挪到 `.r2s_trash/<时间>/`，不删、不直接覆盖；资产库里没有的文件默认不动，`--prune` 才挪走。全部成功后写 `Assets/.r2s_release.json`（版本号和全部文件的哈希）。
- **平台只显示已入库的**：仿真后端读 `Assets/.r2s_release.json`，不在里面、或者哈希对不上（被本地改过）的文件一律当作没有：物体显示为「未入库」（`metadata.json`、`description.json`、库内渲染图逐个核对），布局不计数，干扰物类别和随机化可选项（房间、材质、HDR、干扰物、实例）不列出，`/file` 返回 404。目录（房间、材质）只看资产库里有没有它的文件，不核对目录里每个文件。物体编号占用照旧算上本地的，免得新物体撞号。`5090-2` 的目录照旧可写，直接改动不会出现在平台上，下次同步会被换回已审核的版本（改动留在 `.r2s_trash/`）。没有这个文件的机器（本机开发、隔离目录）照旧显示磁盘上的全部资产。

## 提交和同步

```bash
export R2S_URL=http://<网关>:10081 R2S_API_KEY=r2s_...          # 自己账号的读写 key（右上角「密码与 API key」）
python3 src/real2sim_platform/asset_client.py submit --root <含 Assets/ 的目录> \
    Assets/Object/Real2Sim/Rigid/<类别>/<编号> --note "是什么、怎么检查过的"
python3 src/real2sim_platform/asset_client.py status --root <含 Assets/ 的目录>   # 资产库和这份副本各在哪个版本

ssh 5090-2 r2s sync-assets [--dry-run] [--verify] [--prune]                       # 审核通过后（定时器 10 分钟内也会跑）
```

一次可以交多个路径（物体、布局、整个类别）。`.r2s` 开头的文件不打包。单次最大 8 GB；更大的分几次交，或者在 `dsw-1` 上用 `--import-tar`。`r2s sync-assets` 用 `platform.env` 的 `R2S_ASSET_URL`（网关地址）和 `/data/r2s-platform/asset-sync.key`（只读 key，600），同步完重新扫描，页面马上更新。同步加了文件锁，不会两个同时跑。

## 部署（一次性，要先征得负责人同意：会改共享资产库）

1. **代码**：`split.sh gateway <sha>`（审核页面、操作记录）；`split.sh install-data` 重新生成 `dsw-1` 的 `run.sh`（多了 `--assets-root`、`--assets-archive`），再 `split.sh data <sha>`；`r2s deploy <sha>`（仿真后端认 `.r2s_release.json`；没有这个文件时行为不变，可以先上）。
2. **把现有共享库导进资产库**（约 113 GB）：在 `dsw-1` 上
   `ssh <5090-2> tar -C /data/robodojo-assets -cf - Assets sources | python3 asset_store.py --root /mnt/workspace/r2s-assets --import-tar - --by <名字> --note "5090-2 共享库初始导入"`。
   要走 `dsw-1` 直连 `5090-2` 的路径；经本机或阿里云中转只有 1 MB/s 左右。导入直接发布为版本 1，不走审核。命令行和服务同时发布时，后落盘的一方报错重试，不会互相覆盖。
3. **5090-2 第一次同步**：建一个只读 key 放到 `/data/r2s-platform/asset-sync.key`，`platform.env` 加 `R2S_ASSET_URL`，然后 `r2s sync-assets --dry-run` 看一眼（内容和版本 1 一样时应当没有要下载的），再 `r2s sync-assets`：只写 `.r2s_release.json` 和哈希缓存。不用停平台和评测，不用挪目录。
4. 页面「资产入库」的「5090-2 共享库」一栏应显示版本号和同步时间。

**回滚**：删掉 `/data/robodojo-assets/Assets/.r2s_release.json` 再 `r2s scan`，平台就回到显示磁盘上的全部资产。资产库本身不用动。

## 约束

- 运行目录和隔离目录照旧从 `/data/robodojo-assets/Assets` 软链接或拷贝；要改的部分放自己的覆盖目录，验证后提交，不要直接改共享库。
- 定时同步：`r2s install` 在 `platform.env` 有 `R2S_ASSET_URL` 时装 `r2s-platform-assets.timer`，每 10 分钟跑一次 `r2s sync-assets --if-new`（日志 `state/asset-sync.log`）：版本不变时只补回在 5090-2 上被删掉的已入库文件和软链接（按本地 `.r2s_release.json` 查，不重新下载清单），本地改动不会被定时换掉；出了新版本时，和手动同步一样，被改过的已入库文件挪进 `.r2s_trash/`。同步完成才重新扫描。
- OSS 挂载最多 8 个并发读写，所以备份是一个文件一个文件拷的，大的初始导入之后第一次备份要几个小时，期间不影响审核。
- 提交经阿里云网关转发，阿里云出口带宽小：单个物体（几 MB 到几十 MB）没问题，整批导入走第 2 步的直连。
