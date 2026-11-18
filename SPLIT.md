# 平台拆分：阿里云网关 + 仿真后端 + 数据平台后端

BanzhiFlywheel 的两个板块在不同机器上：仿真平台的数据（场景、物体、任务、回合、评测、GPU）在 `5090-2`，数据集的盘点和 OSS 扫描在 `dsw-1`。
拆分后网页和账号放在阿里云，两个板块各自一个后端，各走一条反向隧道：

```
浏览器 ──HTTP──> Aliyun:10081  gateway.py   页面、登录、账号、API key；按路径转发，每个请求带签名身份
                     ├─ 127.0.0.1:18765 ──隧道──> 5090-2  server.py --gateway-secret   仿真平台（含 /file、/api/sim/status）
                     └─ 127.0.0.1:18766 ──隧道──> dsw-1   data_service.py               数据集（/api/datasets/*、kind=dataset）、长期资产库（/api/assets/*，ASSET_STORE.md）
```

- **隔离**：两个后端只监听本机 `127.0.0.1`，隧道在阿里云一端也只绑 `127.0.0.1`，公网只看得到网关。后端只认网关用各自密钥签的身份（`core.sign_identity`，HMAC-SHA256，含方法、路径和时间戳，5 分钟内有效），浏览器的 cookie 和 API key 不出阿里云；拿到一个后端的密钥也冒充不了另一个。一个后端挂了只影响它的板块：页面顶部提示，另一个板块照常（`GET /api/backends` 查两个后端）。
- **数据就地读**：数据平台后端直接读 `dsw-1` 上的盘点文件和 `_stats/<数据集>/summary.json`（最多每分钟一次，OSS 并发限制见 HANDOFF），不再经 `5090-2` 中转发布；数据平台管理员的修改存在 `dsw-1` 自己的库里。
- **单机照旧**：不带 `--gateway-secret` 时 `server.py` 仍是完整平台（账号、API key、数据集都在一台机器上），本机开发和回滚用这种。线上 2026-11-01 起是拆分的。
- **改代码后怎么上线**：仿真后端 `r2s deploy <sha>`；页面（`index.html` 由网关提供）和账号相关 `split.sh gateway <sha>`；数据集相关 `split.sh data <sha>`。三处跑的可以是不同提交，接口不兼容的改动要三处一起换。

## API key

每个账号在页面右上角「密码与 API key」里建 key，给脚本和 coding agent 用：请求头 `Authorization: Bearer r2s_<id>_<secret>`，接口和网页相同。

| | 只读 key | 读写 key |
| :-- | :-- | :-- |
| 查看（GET） | 可以 | 可以 |
| 新建记录、上传照片 / 视频到新记录 | 不行 | 可以 |
| 修改已有记录 | 不行 | 本账号的记录（`_creator` 是本账号，或是记录上的 `owner` / `submitter` / `assignee`）；该板块管理员的 key 可改本板块全部记录 |
| 删除 | 不行 | 不行 |
| 登录、改密码、管理账号和 key | 不行 | 不行 |

- key 跟随账号的**当前**权限，再按上表收窄：访客的读写 key 仍然不能改仿真平台，非数据平台管理员的 key 改不了数据集。账号被删、key 被撤销或过期（默认 90 天，最长 365 天）立即失效。
- 库里只存 key 的 SHA-256，明文只在创建时显示一次。每个账号最多 20 个；系统管理员能看到并撤销所有人的 key。
- 网页登录的人不受「只改本账号的记录」限制，规则和以前一样。`_creator` 从这次起写入新建的记录，旧记录没有，只能靠 `owner` / `submitter` / `assignee` 或板块管理员。
- **公网入口还是明文 HTTP**，key 和密码一样会被链路上的人看到。要给外部脚本长期用，先给网关加 HTTPS（域名 + 证书，或前面放 Caddy / nginx）。

## 操作记录

网关把每次网页上的修改（登录、退出、登录失败、改密码、账号、key、改记录、上传、审核）和每个带 API key 的请求（包括只读的查看，以及 key 无效被拒的）记在 `state/audit.sqlite3`，和账号库分开；网页上的浏览不记。

- 每条：时间、账号（登录失败时是尝试的用户名）、方式（网页 / 登录 / key 及 key 编号）、IP、方法、路径和参数、结果状态码、耗时、请求大小，以及请求内容（JSON 最多 8 KB，密码、token、secret 一类字段打成 `***`；其他内容只记类型）。
- 系统管理员在「成员管理」底部的「操作记录」查询（账号、方式、关键字、时间、只看失败）和导出 CSV；`GET /api/audit`（`format=csv`），API key 不能查。
- 保留 365 天（`--audit-keep-days`），每天清一次。

## 部署

代码只部署本目录（标准库，不依赖仓库其他部分）。仿真后端仍用 `ops.sh`（`r2s deploy`）；网关和数据平台后端用 `split.sh`，在本机运行。

一次性准备：

1. `split.sh install-gateway`：阿里云装 `python3.11`（系统自带 3.6 跑不了），建 `/opt/r2s-gateway/{releases,state}`、两份密钥、systemd `r2s-gateway`（内存上限 300 MB；这台只有 2 核 1.8 GB，上面还有别的服务）。
2. `split.sh install-data`：`dsw-1` 上建 `/root/r2s-data`（代码、密钥，容器层）和 `/mnt/workspace/r2s-data/state`（库、盘点、日志，NAS），生成隧道密钥并起服务、隧道和备份三个循环（`run.sh`，`setsid nohup`；DSW 实例重建后要重跑；重跑会先停掉旧 `run.sh` 的整个进程组）。按它打印的那行把公钥加到阿里云 `authorized_keys`（只许监听 `127.0.0.1:18766`）。
3. 把 `5090-2` 上现行的盘点文件拷到 `dsw-1` 的 `state/dataset_inventory.json`，再 `data_service.py --db … --import-from <5090-2 的 platform.sqlite3 副本>` 导入数据集修改。
4. `split.sh data <sha>`、`split.sh gateway <sha>`；网关先 `--import-accounts <platform.sqlite3 副本>`，账号、密码和未过期的会话都带过去（公网地址不变，已登录的人不用重新登录）。

切换（几十秒中断）：

1. `5090-2`：`platform.env` 加 `R2S_GATEWAY_SECRET=/data/r2s-platform/gateway.secret`（内容同阿里云 `sim.secret`，600）；`tunnel.env` 的 `R2S_TUNNEL_LISTEN` 改成 `127.0.0.1:18765`，阿里云 `authorized_keys` 里这把隧道密钥的 `permitlisten` 同步改（改前备份）。
2. `r2s deploy <sha>`（已合并的提交）并 `systemctl restart r2s-platform-tunnel`：隧道让出公网 10081。
3. `systemctl start r2s-gateway`：网关接管 10081。`split.sh status` 看两条隧道和服务；浏览器登录，两个板块都能打开，`/api/backends` 两个都 `ok`。

回滚：停 `r2s-gateway`，`5090-2` 删掉 `R2S_GATEWAY_SECRET`、隧道改回 `0.0.0.0:10081`，重启 `r2s-platform` 和隧道。`5090-2` 的账号表一直没动过，可以直接登录；拆分期间在网关上新建的账号、改的密码、建的 key，以及 `dsw-1` 上的数据集修改不会自动带回来。

## 仿真后端状态备份

`5090-2` 的平台数据库和状态目录（`state/platform.sqlite3`、`real2sim/`、`eval_result/`）由 `dsw-1` 每小时拉一份快照（`state_backup.sh`，`run.sh` 的备份循环）到 NAS `/mnt/workspace/r2s-backups/5090-2/<时间>/`：数据库用 SQLite 在线备份后 gzip，文件用 `rsync --link-dest`，没变的文件硬链接到上一份，所以每份只占改动的量；保留最近 168 份（7 天）。同时只跑一份（`flock`）；失败（链路有时掉到几十 KB/s 或断开）的那份留在 `.partial/`，5 分钟后接着传。第一份是全量，约 3.4 GB。在 5090-2 上用 `nice` + `ionice` 读。只有 `dsw-1:/root/r2s-data/backup.env`（不入库：`R2S_BACKUP_HOST=root@<地址>`、`R2S_BACKUP_PORT=<端口>`，用 `dsw-1` 自己连 5090-2 的密钥）存在时才跑；日志 `state/state-backup.log`。

恢复（`5090-2`，先 `systemctl stop r2s-platform`）：`gunzip -c <快照>/platform.sqlite3.gz > /data/r2s-platform/state/platform.sqlite3`，`rsync -a <快照>/files/ /data/r2s-platform/state/`（快照经 `dsw-1` 直连拷回），再启动。

## 约束

- 网关和数据平台后端要 Python ≥ 3.10（`dsw-1` 是 3.12）。
- 账号的显示名每 5 分钟、以及每次账号变动时由网关推给仿真后端（`PUT /api/_members`，只认网关自身的签名），用于登记文件里的署名；`5090-2` 原有的 `users` 表不被覆盖。
- `r2s scan` 在拆分后用签名身份调用（`platform.env` 里有 `R2S_GATEWAY_SECRET` 就走这条）。
- 图片和视频仍从 `5090-2` 经隧道传到阿里云再到浏览器：拆分带来的是隔离和可用性，不是带宽；公网带宽受限于阿里云出口。

## Dataset quality results

Run the data backend with `--qc-datasets-root /path/to/lerobot_v3` to read the existing `scripts/datasets/ds_qc.py` outputs. The tree contains `_status/<id>.json`, `_qc/<id>/summary.json` and `_qc/<id>/results.sqlite`.

Authenticated clients use `GET /api/qc/datasets`, `GET /api/qc/datasets/<id>`, `GET /api/qc/datasets/<id>/episodes?status=reject&code=10010&page=1&page_size=50` and `GET /api/qc/datasets/<id>/episodes/<episode>?subset=<subset>`. Page sizes range from1 to200. Missing mounts or results return404, invalid filters return400, and unreadable artifacts return503. SQLite is opened read-only. The endpoints display the producer's results.
