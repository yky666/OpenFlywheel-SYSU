## 2026-11-15 Prevent pregrasp finger pushes during bottle approach
- Preferred-pose projection/reuse now passes the native hover planner. Latest 162-frame trial tipped the bottle during the joint-space hover sweep, before closure.
- Precontact hover/approach now forbid finger/object contact, preshape at the stationary reset arm, and stop on unexpected native contact. Final alignment stops advancing at first assigned contact and closes at the measured hand pose.
- Source-mesh no-contact hover path is CPU-certified. Left-body continuous hold precedes any right approach; right outer route has CPU endpoint checks only. Private bottle x=0, GPU0 stays released.
- Full native screw task and standard QA remain pending. Run the revised native probe, publish actual videos; full repository collection still lacks qc_lerobot in web export.
