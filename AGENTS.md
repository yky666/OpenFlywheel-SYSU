# RoboDojo — Agent Guide

Project conventions, layout, eval commands, and validation loops live in `CLAUDE.md`; follow it as well.

## Session Handoff (required)

`HANDOFF.md` at the repo root carries context across sessions.

- **Before** editing: read `HANDOFF.md` for current branch, goal, decisions, and open issues.
- **After** finishing any task that changes files: update `HANDOFF.md` — date, current state, what was done, key decisions, validation actually run (or why not), remaining issues/risks, and the entry point for the next session. Keep its existing sections; trim stale detail instead of only appending.
- `HANDOFF.md` holds current state only: a task gets a short entry (≤ 5 lines) at the top of 「最近任务」; detail beyond that, and entries older than a week, go to `docs/history/handoff/<week>.md` (newest first).
- Include the updated `HANDOFF.md` in the same commit as the change. If it conflicts with the code, Git, or test results, those win — fix the file.

## GPU Servers for Simulation

`5090-1` … `5090-15` (15 hosts on one `192.168.0.x` intranet, 8 × RTX 5090, 32 GB each, shared with other users). `5090-7` … `14` are the Slurm cluster (`5090-7`/`8`/`9`, the former `rtx5090-138`/`162`/`180`, joined 2026-11-11): no processes outside Slurm there, submit from the login node `5090-10` (`scripts/cluster/SKILL.md`). `5090-1` … `6` and `5090-15` run simulation and data collection directly; run dirs go under `/data/robodojo-runs/` on each.

- Budget by free memory, at most 4 sim processes per GPU: one takes ~6.5 GB (g1d_pour_beans_plus, 11-04), and 8 fill a card and hang (11-02, `scripts/datagen/SKILL.md`). Look first (`nvidia-smi --query-compute-apps=gpu_bus_id --format=csv,noheader | sort | uniq -c`, bus `05:0N` is GPU N−1, and `--query-gpu=index,memory.used`) and leave cards others use alone.
- Large collection output goes to the host with disk to spare (11-04: `5090-6`, ~180 GB free; `5090-1`'s, `5090-2`'s and `5090-5`'s `/data` are nearly full): collect there, or rsync finished batches there from the other hosts. Check `df -h /data` before a batch.

## Data Platform on `5090-2` (`r2s`)

The team's data-collection platform runs on `5090-2`, apart from everyone's checkouts. `/root/RoboDojo` is a workspace, not the platform: files put there are not shown, and editing it cannot break the platform.

| What | Where | Who writes it |
| :-- | :-- | :-- |
| Platform code | `/opt/r2s-platform/current` → `releases/<sha>/` (a `git archive`, `chattr +i`) | only `r2s deploy` |
| Platform state: database, registrations (`spec.json`, `registration.json`, `appearance.json`, `randomization.json`, `request.json`, `modeling_prompt.md`), photos, published renders and results, the episodes the platform lists | `/data/r2s-platform/state/` (`real2sim/`, `output/`, `eval_result/`, `platform.sqlite3`, `backups/`); hourly snapshots on `dsw-1` (`BanzhiFlywheelWeb/SPLIT.md`) | the platform, and `r2s publish` |
| Shared asset library | `/data/robodojo-assets/Assets` (a mirror of the long-term library; only published files show) | `r2s sync-assets` |

Every `r2s` command runs **on `5090-2`, as root** (`r2s` is `/usr/local/bin/r2s` → `src/real2sim_platform/ops.sh` of the running release; usage: `r2s help`). Paths given to it are paths on `5090-2`.

- **Read a registration** (input for modeling a scene, object, task or evaluation): read-only from the state dir, e.g. `rsync -az --exclude preview/ 5090-2:/data/r2s-platform/state/real2sim/objects/<id>/ real2sim/objects/<id>/` on your machine, or `r2s export <worktree on 5090-2> real2sim/objects/<id>` on the server. Commit registrations and photos from your branch; never copy them back into the state dir.
- **Show your output on the platform** (`preview/`, `check.json`, `instructions.json`, `result.json`, `output/dataset_inventory.json`, eval and QC episodes, ...): `r2s publish <SRC on 5090-2> <DEST under real2sim/ or output/, or eval_result>`; episodes: `r2s publish <run dir>/eval_result eval_result` (`/root/RoboDojo/eval_result` is a workspace, the platform no longer reads it). Replaced files go to `state/backups/publish-<time>/`, registration files are never overwritten, and the platform rescans. Work produced on your machine goes to your run dir first:

  ```bash
  rsync -az real2sim/objects/<id>/preview/ 5090-2:/data/robodojo-runs/<run>/real2sim/objects/<id>/preview/
  ssh 5090-2 r2s publish /data/robodojo-runs/<run>/real2sim/objects/<id>/preview real2sim/objects/<id>/preview
  ```

- **New or changed assets** go to the long-term library on `dsw-1` (`BanzhiFlywheelWeb/ASSET_STORE.md`): `BanzhiFlywheelWeb/asset_client.py submit` with a write key, a simulation-platform admin approves it in 「资产 · 资产入库」, then `ssh 5090-2 r2s sync-assets` brings it into `/data/robodojo-assets/{Assets,sources}` and rescans; the platform shows only what was synced from the library. Until `HANDOFF.md` says the library is live, install by README「改服务器共享资产库」 and then `ssh 5090-2 r2s scan`.
- **Deploy platform code** (only after it is merged into `main`): push the commit to `5090-2:/root/RoboDojo` (`GIT_LFS_SKIP_PUSH=1 git push 5090-2:/root/RoboDojo <sha>:refs/heads/incoming-main`) and the `BanzhiFlywheelWeb` commit it pins (`git -C BanzhiFlywheelWeb push 5090-2:/root/RoboDojo <web sha>:refs/web/<web sha>`), then `ssh 5090-2 r2s deploy <sha>`; it switches back by itself if the release does not come up. `r2s rollback` restores the previous code (not the state dir), `r2s status` shows what runs. Do not start the platform any other way, and do not stash/fast-forward `/root/RoboDojo` to deploy it.
- Never edit `/opt/r2s-platform` or `/data/r2s-platform/state` by hand, and never restart the platform with `pkill`/tmux; it is the systemd unit `r2s-platform` (public tunnel: `r2s-platform-tunnel`).
- **Scripts and agents talk to the platform with an API key**, made by the account in the page (「密码与 API key」): `Authorization: Bearer r2s_…`, same endpoints as the page. A read key only reads; a write key also creates records and changes the account's own ones (its product's admins: all of that product); no key deletes or manages accounts. Rules: `BanzhiFlywheelWeb/core.py`.
- Since 2026-11-01 the platform is split (`BanzhiFlywheelWeb/SPLIT.md`): the page, accounts and keys are on the Aliyun gateway (`r2s-gateway`), this server is the simulation backend (still `r2s deploy`, answering only requests the gateway signed), and the datasets backend is on `dsw-1`. The page, gateway, accounts and data backend are the submodule `BanzhiFlywheelWeb/` (its own repo; `<sha>` there is its commit): deploy them from it with `bash BanzhiFlywheelWeb/split.sh gateway <sha>` / `data <sha>`. Page changes go live only with `split.sh gateway`; accounts are managed on the gateway.


## Cloud Agent environment

Cursor Cloud Agents use a CPU environment. Isaac Sim and the official asset library are not installed; GPU simulation belongs on the configured GPU server. The local macOS machine also skips GPU validation.

- The cloud image provides Python 3.12, ruff 0.11.7 and pytest from `/opt/robodojo-venv`; run `bash scripts/check.sh` as the CPU gate.
- Initialize the pinned `XPolicyLab` and `BanzhiFlywheelWeb` submodules and materialize the model LFS files required by the current CI workflow before testing. Inspect any mesh status changes before staging.
- A local development server can use `src/real2sim_platform/server.py` and its ignored `.cache/` state. Cloud image setup does not imply that the production platform is running locally. Production operations follow the immutable release and split gateway instructions above.
