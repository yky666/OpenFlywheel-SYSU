## 2026-11-15 Measured phone release positioning
- Full release/withdraw ran to 1882 frames, but measured centroid was ~49 mm off before opening and the free phone tipped beyond the box.
- Recenter from actual object pose before lowering and opening; fail if measured arrival is not obtained.
- Use the original phone half-length to propose an offset release near the receiving edge for observed +X tipping; original physics/final judge unchanged.
- CPU endpoint and feedback regressions pass; full native task and standard QA remain unpassed.
