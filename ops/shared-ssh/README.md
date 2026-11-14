# 公共项目目录与受限 SSH

已为 `liuxiaofan` 登记所提供的 Ed25519 公钥，指纹为 `SHA256:WQqggcYJRoDHDHoxZbCpzaHuMdmMYLIBgGJgViHYdcI`。

成员用与该公钥配对的私钥连接。SSH 登录用户名为宿主账号 `yangkaiyuan`，服务器根据公钥绑定成员身份并强制启动对应沙箱。

```bash
ssh -p 21197 -i "<成员自己的私钥文件路径>" yangkaiyuan@121.46.19.2
```

登录工作目录为 `/workspace`。所有已授权成员共用该目录，可创建、读取、修改、重命名和删除其中的项目文件。SFTP 也使用 `/workspace` 路径。

```bash
sftp -P 21197 -i "<成员自己的私钥文件路径>" yangkaiyuan@121.46.19.2
```

管理员在服务器上的路径为 `/home/yangkaiyuan/BanzhiFlywheel-team`，实际位置如下。

```text
/21231_data0/clip3_pointllm_uni3d100k_21197_20261110/BanzhiFlywheel/shared-development/BanzhiFlywheel
```

公共目录包含主仓源码、BanzhiFlywheelWeb、XPolicyLab、IsaacLab、curobo 和完整 Assets 开发副本。资产副本的 45424 个普通文件、5346 个符号链接已核对，普通文件大小与写权限通过，8 个样本 SHA-256 相同，抽查 inode 与原库独立。curobo 的源仓历史为部分克隆，开发副本按服务器现有检出文件初始化了本地 Git 快照。

Python 仿真环境作为只读工具链挂载。成员会话的持久写入范围为公共开发目录，另有 128 MiB 私有临时空间。宿主 HOME、SSH 凭据、正式平台数据库、发布目录和管理员配置在成员沙箱中不可见。内层网络与 GPU 设备隔离，TCP、代理和 X11 转发由公钥限制关闭。当前支持终端、CPU 命令与 SFTP，VS Code Remote SSH 的转发方式尚未接入。

每个 SSH 会话初始额度为 2 CPU、4 GiB 内存、128 个进程、8 小时。每名成员最多 4 个会话，全局最多 8 个。数据盘空闲少于 20 GiB 时结束受限会话。管理员可修改本机可信入口程序中的这些初始参数。

## 管理成员

以下命令由管理员使用自己的完整 SSH 入口执行。

```bash
~/.local/bin/banzhi-team list
~/.local/bin/banzhi-team sessions
~/.local/bin/banzhi-team add liuxiaofan /path/to/liuxiaofan.pub
~/.local/bin/banzhi-team revoke liuxiaofan
```

添加成员时需要平台中已有通过审核的非访客账号。撤销公钥会终止该成员现有受限会话。替换成员公钥也会结束旧会话。平台“成员管理”中停用、删除或改为访客，会阻止后续会话并终止正在运行的受限会话。重新启用账号后，还需有处于启用状态的公钥记录。

可信入口和 bubblewrap 副本位于宿主本地 `~/.local/lib/banzhi-member-ssh`，成员登记在 `~/.config/banzhi-member-ssh/members.json`，会话及审计在 `~/.local/state/banzhi-member-ssh`。这些目录权限为 700，登记和审计文件为 600。管理员原有授权项保存在授权文件的管理区块之外，新成员使用 `restrict,pty,command=...` 的专用授权行。

## 审核和发布

成员在公共源码目录中协作修改。管理员生成私有审核快照时，工具会暂时冻结新的成员登录并结束现有成员会话，使文件形成一致快照，完成后恢复受限登录入口。

```bash
~/.local/bin/banzhi-team snapshot
```

命令输出 `team-reviews/<时间与编号>` 的私有只读快照及相邻 JSON 清单。清单列出文件 SHA-256。指向快照目录外的符号链接会被省略，其原始目标写入 `external_references_omitted`，供管理员审查。Assets 开发变更通过平台的资产提交与审核流程入库，代码审核快照包含其余源码。

管理员在自己维护的隔离工作分支中审查快照、检查差异并测试，通过后合并到自己的 main。复制审核文件到管理员工作分支时排除所有 `.git`，使用管理员维护的 Git 元数据。代码发布入口如下。

```bash
source /home/yangkaiyuan/BanzhiFlywheel-data/activate.sh
r2s-web <已审核并合并到管理员-Web-main-的提交>
r2s deploy <已审核并合并到管理员主仓-main-的提交>
```

固定网页由 Cloudflare Workers 代理到学校服务器，Workers 自身的源码更新也由管理员使用 Cloudflare 授权发布。平台登记、照片、模型和任务视频的业务变更继续使用网页审核队列。

验证覆盖实际 SSH/SFTP 的共享增删查改、私有路径隐藏、根与系统目录只读、符号链接越界、网络隔离、GPU 隐藏、嵌套命名空间拒绝、端口转发拒绝、PTY、cgroup、平台停用终止会话、公钥撤销、管理员登录、公共网页源码修改的发布隔离、私有只读审核快照。结果在 `migration-tools/shared-ssh`。

跨主机 NFS 的数字 UID 冲突仍存在，21197 的 `yangkaiyuan` 为 UID 1019，21231 的 UID 1019 对应 `manager`，21231 的 `yangkaiyuan` 为 UID 1021。该共享存储身份映射需主机管理员统一。受限入口使用的宿主可信程序与授权登记已放在 21197 本地 HOME。

## Web member management integration

The system administrator opens #users to create a Web account with an optional SSH public key, or manages SSH in an existing member row. Status displays the key fingerprint and effective access. Replacing a key closes existing sessions; revoke removes SSH access while preserving the Web account. Account suspension/deletion/guest conversion is enforced by the trusted helper on every session. Only admin browser sessions may use /api/member-ssh; API keys are refused. Private keys are rejected and key input is excluded from request audit bodies. Account creation and SSH enrollment are separate operations: if enrollment fails, the account remains and the UI presents retry.

This server Web Git repository is school-web without a remote; repo has the upstream GitHub origin. Runtime serves only explicit immutable releases selected by r2s-web COMMIT. Member source changes need owner review and merge before deployment.

Validation: 33 Python account/workspace/SSH tests and four Node frontend suites. Live API/SSH smoke results are stored privately under migration-tools after deployment.

## Authorized idle GPU sessions

An administrator can enable GPU access in the member SSH column. This does not occupy a GPU. A member requests a GPU terminal explicitly with `ssh -t -p 21197 -i PRIVATE_KEY yangkaiyuan@121.46.19.2 banzhi-gpu`, or runs a batch command using `ssh ... "banzhi-gpu python script.py"`. Normal SSH/SFTP stays CPU only. At session start the trusted helper checks all GPUs: no compute processes, memory <=512 MiB, utilization <=5%, no existing member GPU-session reservation, and no queued/running platform job on that device. It reserves one available GPU under the member registry lock, exposes that card only, and sets CUDA_VISIBLE_DEVICES to its UUID. Inside CUDA the allocated card is device 0. Each member has at most one GPU session. There is no GPU compute-memory partition; GPU sessions use 4 CPU, 32 GiB host RAM, 256 processes and at most 8 hours. Close the terminal to release the reservation. Disabling GPU permission terminates GPU sessions but leaves CPU-only sessions intact. Platform suspension/key revocation retain their existing enforcement. The common NVIDIA control devices are present, compute devices for other cards are absent; network and host-private directories remain hidden.

This is a normal-user cooperative idle-card allocator, not a host scheduler. It cannot prevent another unrestricted host user from starting a job after the idle check. The platform Web GPU job path remains administrator-approved. Actual GPU compute smoke testing is deferred when all cards are occupied, rather than launching on another users card.

## Current default GPU policy (supersedes idle allocation above)

All current and new member SSH registrations default to GPU access. A normal SSH shell or command sees all GPU compute devices; no banzhi-gpu prefix, approval, idle-card check or per-member card-count limit is used. The legacy banzhi-gpu prefix remains accepted for compatibility. Device visibility itself does not allocate GPU memory or launch computation. CPU/file/network isolation and admin-only publishing remain. Disabling an individual members GPU switch hides GPU devices for new sessions and stops their existing GPU-visible sessions. Existing general SSH session/CPU/host-memory/runtime limits remain.

The Web origin now resolves to private repository yky666/BanzhiFlywheel-SYSU, which contains the full simulation monorepo, not this independent Web root. The owner credential is read from Windows Git Credential Manager and stored in owner-local HOME with mode 600, hidden from member namespaces. No token is tracked. Remote GitHub API authentication and push permission are verified; actual repository writes are not performed. Plain git push requires an explicit refspec to prevent accidental unrelated-main publication.

## Isaac Sim 5.1 member runtime repair (2026-11-14)

The default IsaacLab app apps/isaaclab.python.kit line 41 requires URDF importer exactly 2.4.31. Bundled 2.4.30 lacks an API used by this IsaacLab revision, so do not relax the constraint. The already recovered 2.4.31 extension is mounted read-only over the bundled extension inside member namespaces only. Host pip installation is unchanged. Editable IsaacLab/curobo paths are read-only aliases of public development directories, opened with O_NOFOLLOW and passed as pinned descriptors to bubblewrap by a trusted in-unit launcher. The administrator checkout is not exposed. Kit data/log/cache use private 512MiB tmpfs mounts; /tmp is 1GiB and /dev/shm 512MiB. OS metadata, EULA and public Python paths are supplied. New SSH sessions pick up the fix.

Validation: 40 Python tests, including a real namespace test and symlink escape rejection. Offline dependency solver resolves all 283 extensions to URDF 2.4.31. The actual scripted_demo -> AppLauncher -> default experience reaches Simulation App Startup Complete with no GPU nodes exposed; expected GPU errors are not counted as simulation success. It next identified a missing pick_bucket layout. Only the missing layout JSON was copied from the published nativecollection004 snapshot, with SHA/provenance in migration-tools/member-sim-diagnosis-20261114/layout_restore.json. This recovery baseline includes the previously documented basket X+30mm clearance adjustment, not a claim of exact real-video alignment. No registration/state was edited. All GPUs currently belong to other users, so full GPU expert/render validation is pending.

### Kit thread ceiling follow-up

A cgroup-bounded AppLauncher probe reproduced Resource temporarily unavailable with TasksMax=256: 254 threads observed and pids.events max=1. With TasksMax=1024 the same no-GPU probe reached Simulation App Startup Complete, observed 697 threads and max=0. GPU-visible member sessions therefore use TasksMax=1024; CPUQuota=400%, MemoryMax=32G and the 8-hour runtime limit remain unchanged. CPU-only sessions retain TasksMax=128. See private thread_check_256.json/thread_check_1024.json. This is separate from the original URDF dependency mismatch. No GPU computation was started.
