## 2026-11-15 Restore transition after both cup lifts
- Native cup trial confirmed bilateral grasp and 105 mm lifts, then stopped before pouring because OpposedPinchPour lacked its measured table-height alias. Initialize it from native telemetry and cover the constructor.
- Release duplicate idle reservations on owned GPU1/2 through their normal stop files, retaining Bench holders and all active experiments. GPU0 remains excluded.
- Retry folder thumb-preload using standard startup/running memory floors. Phone right-side floor-release and independent serial cup trials continue.
- Full native task success and standard QA remain pending. Repository-wide collection still lacks qc_lerobot in the web export.
