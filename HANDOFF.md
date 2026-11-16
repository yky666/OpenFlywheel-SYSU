2026-11-16 Wuji2.2 four-task full native/standard QA remain pending; continue from runs/roborsr-grasp-v4-20261114.
Removed the extra horizontal-finger assumption. Per-task 3D finger axes now propagate through cap/cup frames, while outside inward/downward palms and physical gates stay active.
Using recovered Dex1 controllers for low approach, stable contact before lift, and measured placement sequencing. New source candidates check Wuji joint bounds, full hand meshes and arm IK.
52 focused tests and lint/format pass; full check blocked by existing missing qc_lerobot.
Native replay publishing remains active, including per-episode QA and both RGB streams. GPU0/1 available at inspection, 2/3 lack single-sim memory.
