# Wuji2.2 contact-aware priors

Development is under /data0/yangkaiyuan/roborsr-20847/worktrees/wuji22-contact-priors on21231.

Latest source939 native folder789 and phone973 lost opposed loaded contact during trial lift. Cap safe-preshape1238–1251 reached right alignment, but unilateral index contact increased bottle tilt and left load was lost. Full native and standardQA remain0/20.

Four task expert_motion_prior.json files carry per-phase natural language, palm and five-finger roles, measurable exit conditions and recovery actions. Task-specific clips are empty and text is explicitly an engineering proposal. OakInk2 and DexCap support annotation and retargeting methodology. A DexCap bimanual reference frame at3s was inspected for generic two-hand object handling only. No contact forces were inferred from it.

Opt-in stop_on_first_contact uses existing native first-contact alignment while retaining cylindrical closure. Cup candidates stop the final alignment at native contact and avoid a rigid recenter into the contacted object. Flat-prop post_contact_preload_frames retains wrist pose, limits each extra finger command increment to0.001rad, checks existing native contact/slip and10mm material displacement, then reconfirms consecutive grip before lift.

CPU and native receipts are appended after execution.

Validation on21231 data0 worktree completed. Focused76 passed and4 subtests. bash scripts/check.sh 939e58b6 produced627 passed,9 skipped,124 subtests, and the same3 baseline platform failures in test_split and test_asset_store. Ruff and whitespace checks passed. Four prior records passed JSON/per-hand completeness validation. GPU trials remain pending admission at this commit.

Follow-up preserves the measured TCP-to-cap local offset when stop_on_first_contact is selected. Otherwise the existing cap-centre servo would erase the early-contact stop and reintroduce unilateral pushing. Default servo behavior is retained. Cup entry also accepts the existing required_grasp_digits subset of intended contact groups, with the original consecutive load/lift/slip gates intact. Native602f9bd3 wave has four active trials on20847 GPUs0/5 and21197 GPUs0/2, plus a queued cap-height comparison. Public bridge now retries transient NFS stale handles per record.

Follow-up CPU gate completed with628 passed,3 unchanged baseline platform failures,9 skipped,124 subtests. Native trials continue on immutable602f9bd3 source; source changes to TCP offset and cup required-contact binding are pending a separate native wave.

Three sampled frames each from historical Dex1 phone, cap and beans videos were visually inspected and time-stamped in their task prior JSON. Captions record visible jaw/wrist/object relationships. Forces, hidden contacts and Wuji finger joint values remain unobserved. The phone reference starts upright; current grasp proposals use measured layout geometry. Folder currently has an engineering prior and native failure diagnostics; a matching successful pad-return reference has not been annotated.

Initial602f9bd3 outcomes are cap1250 lost left hold during cap closure, cup471 displaced before closure, folder836 lost opposed contact during lift, phone947 unconfirmed initial closure. All four remain full native and standardQA failures; videos are published by the existing pipeline. Follow-up covers cup first contact during earlier hover/approach and keeps the20mm object-displacement reference tied to actual initial object centre. Phone retains its original extra grip-confirmation window before optional preload. Focused91 tests/5 subtests passed; CPU629 passed,3 unchanged platform failures,9 skipped,125 subtests. Fixed-reference and free-reference underside folder candidates failed arm-IK screening and were not admitted to GPU.
