# Integration completion and rollout — 2026-11-21

The missing public modules are now implemented locally; they are explicitly reconstructed compatibility code, not claimed upstream recovery.

## Source index

`pick_anything_v2_index.py` emits per-episode layout/source/license rows, preserves collection ordering, verifies the recorded layout SHA and index checksums, and supports commercial subsets. Unknown provenance remains unverified and noncommercial. The category registry is derived from the existing shared asset inventory using Real2Sim/Blocks/FMB/RoboDojo lookup priority; it reproduces the pool's39 Real2Sim,33 official RoboDojo and256 GenieSim identities. RoboDojo's Apache-2.0 dataset card was verified at Hugging Face revision1127bda94f172d757386945af3eb3a6754d1a4e6. Existing importer licenses remain attributed separately.

## Partial asset mirror

The new root `asset_client.py pull` supports the existing platform release/blob HTTP API and a read-only SSH provider. It consumes `needed_assets.py` requirements, library alternatives and optional paths; resolves in-library aliases; verifies file sizes/SHA-256; reuses a content cache; preserves replaced local files in `.r2s_trash`; and writes a **partial** receipt, never the complete-library release marker. Actual SSH phone-cradle pull verified5 files, and an authenticated HTTP pull verified the two current school-room files. Existing full submit/sync/status clients remain unchanged.

```bash
python scripts/datagen/needed_assets.py --env-cfg g1d --task g1d_pick_anything --layouts LAYOUT > needs.txt
python asset_client.py pull --url PLATFORM --key-file KEY --paths-from needs.txt --root RUN/assets --cache CACHE
# Or the existing read-only SSH asset source:
python asset_client.py pull --ssh HOST --source-root SHARED_ROOT --paths-from needs.txt --root RUN/assets --cache CACHE
```

## Independent QA

Legacy `audit.check_episode` still returns a metrics dictionary. `check_episode_report` additionally reports recomputed motion metrics, violations and metadata availability. Collection opts in with `--motion-audit`, recording native joint limits/contact diagnostics and sidecar motion metrics. `audit.py --strict-motion` rejects missing metadata or violations and invalidates any old positive release certificate before starting, so a failed re-audit cannot retain a prior qualified status. Task physical criteria remain the plugin's independent audit. Angular acceleration/jerk remain reports where no measured real limit is available. Multi-joint hand commands do not inherit scalar normalized-jaw rate limits: undeclared hand units/rates or missing arm position limits are explicitly unverified and rejected by strict motion QA.

## Current school scene

Submission20261121-163644-f78cf0 was reviewed under the authorized administrator session and published as shared-library **release7**. The standard `r2s sync-assets` path synchronized the mirror; platform source outputs were published with `r2s publish`, preserving registration inputs. Both shared `Room/real_scene4/real_scene4.usd` and `Room/real_scene4_roborsr_current/real_scene4_roborsr_current.usd` now match37b6e776. Platform GLB c6ead955 matches the reconstruction's source. The exact four-panel source snapshot and deterministic assembly/check entry replace the stale default builder; the procedural predecessor is retained in `legacy_build_scene.py`.

The new registered room alias also needs recognition by the existing wheel/floor support classifier. Two previous school cap blockers had `actual_solid_overlap=false`; recognizing that exact alias restores the existing support gate, without changing margins, support depth or collision limits. The123 Aurora adapter checks pass. Native task success remains independently unproven by these source/scene checks.

## Experiment continuation

Two20847 cup attempts were interrupted by ENOSPC, not judged as physical failures. Their original source volume is full. New raw/cache/output files now use the existing writable `/data2/yangkaiyuan/roborsr-output-20261121` scratch area; authoritative development remains in the migrated master directory. No mount or administrator access was created. Six Wuji2.2 candidates continue: two cup-feedback retries, two balanced loaded right-cap closure trials, and loaded phone/folder trials. The existing screened poses and all contact/motion gates remain in force. Aurora's current-school cap trial uses the fixed support identity; other active attempts remain intact. Independent trial receipts and completed RGB debug histories are synchronized to the existing platform, never promoted from a partial grasp.

## Rollback

Keep the previous immutable platform release and shared-library release6. Code deployment uses the existing user-owned `migration-tools/r2s` and `r2s-web` release procedures. Scene publication creates state backups; partial pulls keep replaced local files. Revert code and restore the prior reviewed asset release together if a scene rollback is necessary. Current Wuji/Aurora isolated runtimes remain pinned and are not overwritten by platform deployment.

## Deployment receipt

PR21 merged and deployed as `f16cc984bf19a9dbc0b2bb26ca81ffbd3f8e1015`, with school Web `c38a65d82fb7dff25e6f088ff4c4b050c09c0c45` from merged PRs22/23. Source files are present in the immutable running release; the rescan lists93 tasks. Public HTTPS Bench and both Wuji/Aurora progress endpoints return200; the latest20-control school-cap failure video returns206 video/mp4. Shared release7 is visible in the public snapshot. The temporary write key used for publication was revoked. Native success and full QA remain separate from these deployment checks.

The imported REAL_* motion constants are the existing expert controller envelope; this integration does not establish measured human-demonstration or hardware maximum speeds.
