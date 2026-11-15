## 2026-11-15 Correct the left cylindrical wrap before right-cap approach
- Latest native failures are 629 frames (index/middle self contact) and 719 frames (middle touched early, thumb never acquired). Full task and standard QA remain unpassed.
- Added validated cylindrical grasp references and explicit outer-palm frames. Bounded power closure keeps moving the thumb after another finger touches; original native collision, 10 mm displacement and 15 degree tilt gates remain active throughout approach.
- Three source-mesh screened power-wrap candidates are ready for native runs on GPUs 1–3. CPU prop tests pass 28/28; these candidates carry no native-success credit. Private bottle x=0, GPU0 stays released.
- Next run the three candidates, confirm continuous left-body hold and stability, then right outer cap grasp, native screw release/place and independent standard QA. Global check still has missing qc_lerobot in web export.
