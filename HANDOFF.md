## 2026-11-15 Prevent pregrasp finger pushes during bottle approach
- Preferred-pose projection/reuse now passes the native hover planner. Latest 162-frame trial tipped the bottle during the joint-space hover sweep, before closure.
- Precontact hover/approach now pass without pushing the bottle. Latest trial reached 473 frames, then final alignment was rejected because an unused middle finger crossed the tabletop. Tucked preshape and full hover/approach/final-alignment paths are now CPU-certified; stop forward alignment on first native contact.
- Source-mesh no-contact hover path is CPU-certified. Native body velocities are logged and must settle below original 0.03 m/s and 0.2 rad/s thresholds before any right approach; right outer route has CPU endpoint checks only. Private bottle x=0, GPU0 stays released.
- Full native screw task and standard QA remain pending. Run the revised native probe, publish actual videos; full repository collection still lacks qc_lerobot in web export.
