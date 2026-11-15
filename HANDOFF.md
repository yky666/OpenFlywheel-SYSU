## 2026-11-15 Continuous folder approach branch
- Parallel-pad front-edge proposal passed static mesh/IK but the long approach reached an actual wrist acceleration spike before contact (410 frames).
- Approach/align now use <=15 mm Cartesian targets, measured current IK seeds and pose confirmation to avoid a distant cached branch switch.
- Original measured motion, contact/collision and whole-task thresholds unchanged; both failure cameras are rendered.
- No complete native or standard QA pass yet; retry the same private debug layout and hand proposal.
