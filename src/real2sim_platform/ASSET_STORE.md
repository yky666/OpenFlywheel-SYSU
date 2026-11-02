# 长期资产库：dsw-1 存、网页审核、5090-2 只读镜像

`5090-2` 是开发和仿真机器，经常有人改动，共享资产库 `/data/robodojo-assets/{Assets,sources}` 很容易被弄坏。改成：

```
建好资产的机器 ──asset_client.py submit（读写 key）──> 网关 ──> dsw-1 data_service.py ──> /mnt/workspace/r2s-assets（NAS）
                                                                                     └─ 每次入库后增量备份到 /mnt/data/r2s-assets（OSS）
仿真平台管理员 ──网页「资产 · 资产入库」审核──> 通过才发布为新版本
5090-2 ──asset_client.py sync（只读 key）──> store/{Assets,sources} ──只读 bind mount──> /data/robodojo-assets/{Assets,sources}
平台（server.py）只显示镜像里已入库的物体和布局
```

- **资产库**（`asset_store.py`）：文件按 SHA-256 存一份（`blobs/`，写完只读），每个版本是一份完整清单（`releases/<n>.json.gz`：路径 → 哈希和大小、软链接 → 目标），`releases/log.jsonl` 记谁在什么时候、按哪个提交发布、改了多少。旧版本一直在，回滚就是让镜像同步到旧版本，或者把旧版本的文件重新提交。
- **范围**是整个 `Assets/` 加 `sources/`：库里有绝对路径软链接指到 `/data/robodojo-assets/sources/`，所以镜像也必须放在这个路径下。软链接原样保存；绝对链接只能指到 `/data/robodojo-assets/` 里面，悬空的链接只给警告。
- **提交**只能用 API key（读写），访客账号不行；网页上不能上传。提交只增加或替换文件和链接；删除在 `dsw-1` 上用命令行 `--remove`，同样是一个新版本。
- **审核**在网页「资产 · 资产入库」：列出改动、新增大小、渲染图和检查结果（父路径冲突、目录被文件替换、链接越界、坏 JSON 是错误，直接拒收；物体目录缺 `metadata.json` 或 USD 是警告）。仿真平台管理员（网页登录，不能用 key）通过就发布为下一个版本，驳回要写理由。通过时会重新检查一遍，因为期间可能有别的提交先入库。
- **镜像**：`sync` 只下载哈希变了的文件并校验 SHA-256，链接按清单重设；镜像里多出来的文件挪到 `.r2s_trash/<时间>/`，不删。全部成功后才写 `Assets/.r2s_release.json`（版本号和全部文件的哈希）。平台读这个文件：没在里面、或者 `metadata.json` 的哈希对不上的物体，显示为「未入库」，布局不计数。没有这个文件的机器（本机开发、隔离目录）照旧显示磁盘上的全部资产。

## 提交和同步

```bash
export R2S_URL=http://<网关>:10081 R2S_API_KEY=r2s_...          # 自己账号的读写 key（右上角「密码与 API key」）
python3 src/real2sim_platform/asset_client.py submit --root <含 Assets/ 的目录> \
    Assets/Object/Real2Sim/Rigid/<类别>/<编号> --note "是什么、怎么检查过的"
python3 src/real2sim_platform/asset_client.py status --root <镜像目录>   # 资产库和镜像各在哪个版本
python3 src/real2sim_platform/asset_client.py sync --root <镜像目录> [--dry-run] [--verify]
```

一次可以交多个路径（物体、布局、整个类别）。`.r2s` 开头的文件不打包。单次最大 8 GB；更大的分几次交，或者在 `dsw-1` 上用 `--import-tar`。`--verify` 重新算镜像里每个文件的哈希，不信任按大小和修改时间缓存的结果（`.r2s_hashes.json`）。

## 部署（一次性，要先征得负责人同意：会改共享资产库）

1. **代码**：`split.sh gateway <sha>`（审核页面、操作记录）；`split.sh install-data` 重新生成 `dsw-1` 的 `run.sh`（多了 `--assets-root`、`--assets-archive`），再 `split.sh data <sha>`；`r2s deploy <sha>`（仿真后端认镜像文件；没有镜像文件时行为不变，可以先上）。
2. **把现有共享库导进资产库**（约 113 GB）：在 `dsw-1` 上
   `ssh <5090-2> tar -C /data/robodojo-assets -cf - Assets sources | python3 asset_store.py --root /mnt/workspace/r2s-assets --import-tar - --by <名字> --note "5090-2 共享库初始导入"`。
   要走 `dsw-1` 直连 `5090-2` 的路径；经本机或阿里云中转只有 1 MB/s 左右。导入直接发布为版本 1，不走审核。命令行和服务同时发布时，后落盘的一方报错重试，不会互相覆盖。
3. **5090-2 改成镜像**（`/data` 只剩约 58 GB，必须原地挪，不能拷一份）：先停 `r2s-platform` 和正在跑的评测、采集，
   ```bash
   cd /data/robodojo-assets && mkdir store && mv Assets sources store/ && mkdir Assets sources
   mount --bind store/Assets Assets && mount -o remount,bind,ro Assets   # sources 同样
   ```
   写进 `/etc/fstab`（`/data/robodojo-assets/store/Assets /data/robodojo-assets/Assets none bind,ro 0 0`，`sources` 同样），重启后还在。然后用一个只读 key `sync --root /data/robodojo-assets/store --verify`：内容和版本 1 一样时不下载，只写镜像文件；多出的文件进 `.r2s_trash/`。
4. **定时同步**：`5090-2` 上每 5 分钟 `sync --root /data/robodojo-assets/store`（systemd timer 或 cron，key 放 `/data/r2s-platform/asset-sync.key`，600）。同步加了文件锁，不会两个同时跑。
5. 页面「资产入库」的「5090-2 镜像」一栏应显示版本号和同步时间；「物体资产」里没入库的物体显示「未入库」。

**回滚**：卸掉两个 bind mount、`mv store/Assets store/sources .`，删掉 `Assets/.r2s_release.json`，平台就回到直接读磁盘。资产库本身不用动。

## 约束

- 运行目录和隔离目录照旧从 `/data/robodojo-assets/Assets` 软链接或拷贝；它现在是只读的，要改的部分放自己的覆盖目录，验证后提交。
- 镜像只有一个写入口（`sync`）；`store/` 是可写的，别直接在里面改：下次同步会把改动挪进 `.r2s_trash/`，或者被清单里的版本覆盖。
- OSS 挂载最多 8 个并发读写，所以备份是一个文件一个文件拷的，大的初始导入之后第一次备份要几个小时，期间不影响审核。
- 提交经阿里云网关转发，阿里云出口带宽小：单个物体（几 MB 到几十 MB）没问题，整批导入走第 2 步的直连。
