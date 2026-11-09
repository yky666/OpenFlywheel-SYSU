# Branch housekeeping — 2026-10-31

## Scope and recovery

Initial inventory: 105 local branches; 83 non-main branches fully contained in origin/main; 21 branches with commits outside main. Backed up local/origin refs and Git history in a local bundle before deletion. The backup does not include uncommitted files or LFS payloads; these remain in their original worktrees. Main checkout and all dirty worktrees were preserved.

Local recovery manifest: `~/.codex/backups/robodojo-branches-20261031/` (`refs.txt`, `branches.bundle`, `audit.json`, cleanup logs). Recover a deleted branch with `git fetch /absolute/path/to/branches.bundle refs/heads/<branch>:refs/heads/<branch>`. Detached archived directories remain registered with `git worktree list`.

Cleanup result: 105 → 31 local branches (including this housekeeping branch); 57 merged remote branches deleted; 37 clean worktrees detached while retaining all local files. Dirty merged branches remain. Redundant RSI ancestor names were archived locally; their remote refs remain available until the outstanding RSI integration is resolved.

## Integration queue

Update: `rsi-lerobot`, `rsi-release`, `rsi-openwam-start`, and `rsi-exam-r1` were integrated together after CPU checks (142 passed, 5 skipped, 82 subtests passed). The table below preserves the pre-integration inventory; those four entries and their ancestor snapshots are no longer pending. Expert collection remains separate.

Counts below are commits outside main, not independent changes; ancestor branches overlap. No simulation code was merged as part of housekeeping.

| Branch | Commits outside main | Disposition |
| --- | ---: | --- |
| `chongzheng/datagen-generalization-spec` | 1 | Retain; review against current main before integration |
| `chongzheng/eval-motus-lab-beans` | 1 | Retain; review against current main before integration |
| `chongzheng/eval-openwam-g1d` | 2 | Retain; review against current main before integration |
| `chongzheng/objects-nongfu-refine` | 9 | Retain; review against current main before integration |
| `chongzheng/platform-object-libraries` | 1 | Retain; review against current main before integration |
| `chongzheng/platform-ui-refresh` | 1 | Retain; review against current main before integration |
| `chongzheng/rsi-data-experts` | 44 | Retain; review against current main before integration |
| `chongzheng/rsi-data-experts-b` | 28 | Dependency snapshot, contained in `chongzheng/rsi-data-experts` |
| `chongzheng/rsi-dlc` | 34 | Dependency snapshot, contained in `chongzheng/rsi-lerobot`, `chongzheng/rsi-openwam-start`, `chongzheng/rsi-release` |
| `chongzheng/rsi-evalspeed` | 35 | Dependency snapshot, contained in `chongzheng/rsi-lerobot`, `chongzheng/rsi-openwam-start`, `chongzheng/rsi-release` |
| `chongzheng/rsi-exam-r1` | 6 | Retain; review against current main before integration |
| `chongzheng/rsi-lerobot` | 47 | Retain; review against current main before integration |
| `chongzheng/rsi-openwam-start` | 47 | Retain; review against current main before integration |
| `chongzheng/rsi-release` | 47 | Retain; review against current main before integration |
| `chongzheng/rsi-sealed` | 14 | Dependency snapshot, contained in `chongzheng/rsi-dlc`, `chongzheng/rsi-evalspeed`, `chongzheng/rsi-lerobot`, `chongzheng/rsi-openwam-start`, `chongzheng/rsi-release` |
| `chongzheng/rsi-train` | 9 | Dependency snapshot, contained in `chongzheng/rsi-dlc`, `chongzheng/rsi-evalspeed`, `chongzheng/rsi-lerobot`, `chongzheng/rsi-openwam-start`, `chongzheng/rsi-release` |
| `chongzheng/x5-experts` | 2 | Dependency snapshot, contained in `chongzheng/rsi-data-experts`, `chongzheng/rsi-data-experts-b`, `chongzheng/x5-stack-bowls-loop` |
| `chongzheng/x5-stack-bowls-loop` | 3 | Retain; review against current main before integration |
| `codex/object-image-fit` | 1 | Retain; review against current main before integration |
| `codex/surface-material-pools` | 1 | Retain; review against current main before integration |
| `codex/sync-dataset-inventory` | 3 | Retain; review against current main before integration |

RSI integration order: reconcile data experts separately from the training/release chain. The terminal branches `rsi-lerobot`, `rsi-openwam-start`, and `rsi-release` diverge; none contains the other two. Do not choose one by its date or commit count. `rsi-exam-r1` and `x5-stack-bowls-loop` also retain independent work.

## Preserved work and next steps

- Dirty main remains 314 commits behind the audited origin/main. Its existing edits must be committed in their owning task or explicitly moved before fast-forwarding main. This cleanup did not stash, reset, or commit those edits.
- Dirty worktrees remain on their original branches. This includes object/scene work, the RSI audit changes on `rsi-openwam-start`, and the datagen skill changes on `rsi-release`.
- Clean obsolete worktrees with ignored files were detached at their exact existing SHA; local assets and caches remain in place. Remove these directories only after their local files are reviewed or moved.
- Preserve open draft PR #54 (`yangkaiyuan/fix-flexible-evidence`). Use an explicit origin repository for GitHub CLI; the default repository points to upstream.
- Apply the lifecycle rules in CLAUDE.md to every subsequent task.

## Validation

Git ancestry and pairwise branch containment were checked; `git cherry` was recorded locally. No GPU validation is required for this documentation/refs-only change. CPU check results are recorded in HANDOFF.md.
