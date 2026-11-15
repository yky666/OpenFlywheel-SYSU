## 2026-11-15 Bilateral outer-palm screw grasp debugging
- The archived 473-frame clip only probes right-cap contact and uses the left palm normal for the mirrored right hand. Web labels now explain this scope.
- Bind the new bilateral candidate to prop_pinch_probe_v1. Resolve bottle/cap from one native articulation, require left-body stability before right approach, and retain native contact/geometry limits. Replan reachable outer-palm swivel and hover from measured native frames. Left-body grasp uses assigned finger contacts; the right cap keeps thumb/index contact scope.
- Cup and phone native trials continue on GPUs1–3; GPU0 remains released. Folder still loses opposed contact at lift. Serial cup trial failed at transfer endpoint; its two videos are archived on the page.
- Full screw trajectory, original screw judge integration and standard QA remain pending. Focused CPU contracts pass; repository-wide collection lacks qc_lerobot in the web export.
