## 2026-11-15 Reuse physically screened bottle-grasp branches
- Corrected policy order is left-body hold first, right outer-side cap approach second. Full native screw task and standard QA remain unpassed.
- Latest left-hold retry stopped at its first hover endpoint. Re-optimizing a valid preferred pose drifted wrist pitch from the screened 1.30 rad branch to a self-colliding 1.585 rad branch.
- PosePlanner now rechecks preferred poses against current FK, nominal bounds, arrival tolerance and live geometry before reuse, sharing the existing cached-pose validation path. Focused regression covers reuse and collision rejection.
- Rerun the lateral-preshape left hold on owned GPUs1–3, GPU0 released. Private bottle x=0. Original screw trajectory/judge integration and right approach remain pending; full repository collection lacks qc_lerobot in the web export.
