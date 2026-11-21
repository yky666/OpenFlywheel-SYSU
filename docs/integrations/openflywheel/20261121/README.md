# OpenFlywheel integration and recovery audit — 2026-11-21

Current follow-up: [completion, interface compatibility and rollout](FOLLOWUP.md). The findings below retain the original audit boundary; missing public modules have now been reconstructed locally and school release7 is synchronized.

Source: https://github.com/Zheng-Chong/OpenFlywheel/tree/4955995b0dabc9ac4fddba2109439bcd9c1d078c

## Integration boundary

The independent `integrate/openflywheel` branch starts at platform main `6fb6cea7`, preserves Aurora continuation `b62b54f0`, and adds the public snapshot's 90 missing paths. This is a review candidate, not a production deployment or evidence of physical success. Wuji runtime `1f714825` remains separate: an attempted full merge had 24 conflicts and was aborted. Shared assets, active GPU checkouts and the live Web deployment were not replaced.

Included: articulated-object conversion/inspection for ArtVIP, PartNet Mobility and RoboCasa; cup/handle/support metadata tools; layout generators and scripted-expert plugins for pick/place/put-in/handover/sort/open; rigid bean packs and grasp metadata; reward/layout support; six missing task configs and TaskEnv classes. Existing object names are preserved and 1,573 previously unknown names appended. Existing Aurora hooks, calibrated cup defaults, collector/export contracts and native safety gates are retained.

Six added tasks: `g1d_handover_anything`, `g1d_open_anything`, `g1d_place_anything`, `g1d_put_anything_in`, `g1d_sort_anything`, `g1d_pour_beans_real520`. Their code/config existence is checked; new plugins have not passed GPU native validation, standard QA or the RoboRSR frozen evaluation protocol. Do not mark them as benchmark successes or launch batch collection from this branch yet.

The public snapshot supplies one school reconstruction source and 16 object specification directories, not a complete installed asset library. Its old school scene must not overwrite the newer four-panel scene currently used by RoboRSR.

## Findings: content present outside the main repository

- The shared library has **4,479 object instance directories** and **20 Room directories**. All 4,479 have a non-pointer root USD file; 972 use names other than `object.usd`. This inventory verifies file presence, not valid physics or license approval.
- A4 folder, home mark, phone cradle, phone box, blue three-slot rack and target mat are present in shared storage. Their exact IDs, file sizes and tracked-source findings are in `special_assets.json`; runtime geometry is not carried by either source tree under those IDs. They were not lost simply because a checkout does not contain them.
- The current school room is an isolated runtime binding (`real_scene4_roborsr_current`), while the ordinary shared/default school room and public snapshot still describe the older version. Source, shared asset publication and runtime binding must be reconciled before switching any benchmark scene.
- Thirty worktrees were inventoried: simulation implementations and Web implementations have different histories. The Web checkout currently has independent work beyond source main. Replacing it with the public simulation snapshot would lose platform functionality.
- Five dirty implementation worktrees have exact binary Git patches saved under `uncommitted_source/`. These patches are recovery evidence, not automatically applied changes. Eighteen current Aurora experiment/controller/QA Python files are preserved as inert `.py.txt` snapshots with SHA-256 manifests. Active runtime tools still need modularization and portable paths before becoming general platform services.

## Items to request or recover

| Item | Evidence / consequence | Required next input or action |
| --- | --- | --- |
| `scripts/datagen/pick_anything_v2_index.py` | Referenced by public layout index tests but absent from the public snapshot and inspected source main | Ask upstream for the matching source and dataset-license provenance; do not invent index/license contents |
| `asset_client.py` | Referenced by `needed_assets.py` pull instructions but absent from the public snapshot | The existing Web client supports submit/sync/status, not this SSH pull command; obtain the matching contract or review an adapter without replacing the platform asset client |
| Shared runtime geometry and descriptions | Specs/source do not reproduce the installed object library | Keep shared storage as asset authority; package selected assets with manifests and existing license constraints |
| New school reconstruction publication | Current isolated room differs from shared/default room | Recover and review the current room source/binding before publishing it as the new shared default |
| Wuji versus Aurora expert changes | Both branches have valid distinct modifications and 24 full-merge conflicts | Port task-specific hooks incrementally; retain pinned runtime branches until regression and GPU proof |
| Public audit/export/collector delta | Public audit changes the `check_episode` return contract; local cloth/standard QA still consumes the existing dictionary contract | Retain the working local pipeline; port public reporting changes separately with compatibility tests. Imported motion helpers are not automatically enabled |
| Web integration | Public repository has no current school Web backend | Integrate through the current platform API and Web branch; source import does not enable UI collection/evaluation by itself |

## Candidate expert entry points

Six base plugins are registered as source-pinned candidate versions; `candidate_experts.json` records their versions and fingerprint sizes. Use `python scripts/datagen/experts.py list --task TASK` to inspect them. These versions pin integration commit `6f5ba478` and carry no native/QA acceptance claim. Existing expert histories remain unchanged.

## Reproduce the audit

```bash
python scripts/internal/source_inventory.py --upstream-ref openflywheel/main \
  --compare platform_main=6fb6cea747613fd5cf3d8fb778acd6deeea2abe5 \
  --compare aurora=b62b54f0 --compare wuji=1f714825 \
  --assets /path/to/Assets --out /tmp/source_inventory.json
python scripts/internal/task_inventory.py --format json --check
bash scripts/check.sh
```

`source_inventory.json` compares pinned Git trees before integration. Counts are path/blob differences, not claims that every difference is missing functionality. `server_inventory.json` records actual server paths, worktree revisions and asset presence. `integration_lock.json` pins the import boundary. `validation.json` records actual checks, including failures. No historical endpoint certificate, CPU test, rendered clip or source import counts as native task success.

## Validation result

The full CPU gate reports **872 passed, 14 skipped, 422 subtests passed, 5 failures**. Two failures require the missing public index module; three require the 21197 member-sandbox workspace unavailable on the 21231 check host and are also present in the preserved Aurora baseline. Targeted new-tool tests pass (27 passed, 3 skipped); task inventory, lint, formatting and whitespace checks pass. These failures remain visible and the branch stays draft. See `validation.json`.

## Rollback

This branch is isolated. Continue using the existing pinned Wuji/Aurora runtimes and current Web release. No shared library or production migration is necessary to abandon this candidate. Recovery snapshots must never be executed or applied wholesale.
