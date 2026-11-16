2026-11-16 Wuji2.2 four-task native/standard QA still pending. Active private trials and automatic RGB/QA publishing in runs/roborsr-grasp-v4-20261114.
Corrected cap entry: 4cm outward plus 2cm hover is IK-reachable, while the old 10cm outward/9cm rise endpoint is beyond limits.
Planner records kinematic versus geometry rejection; cap guard preserves separate original collision pieces and refreshes them after left-hand bottle stabilization.
Phone source IK succeeds but its previous free-finger profile self-intersects. Coupled-finger source searches retain actual joint, self/scene collision and loaded-contact gates.
56 focused tests and lint/format pass. Full check remains blocked by missing qc_lerobot. Next run uses separate bottle/cap collision pieces; native success remains unverified.
