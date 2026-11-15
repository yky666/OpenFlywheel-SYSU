## 2026-11-15 Correct support frame and Cartesian servo lead
- Cup support used AABB centre against convex-vertex mean, falsely rejecting its static start by 3.3 mm; now reuse one reduced local hull.
- Correct lift lookahead for the existing 1.5/s position gain; keep 0.4 rad/s, 0.6 rad/s2 and all mesh/support limits.
- Regression checks preserve rejection of actual 3 mm support drag; measured phone grasp/lift passed but placement IK failed.
- No complete native task or standard QA success yet; fresh cup/folder native trials required.
