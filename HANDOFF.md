## 2026-11-15 Balanced opposed contact closure
- Corrected folder geometry still moves forward during closure, leaving the top thumb outside the edge while the index remains in contact.
- Optional balanced closure holds the first contacting digit until thumb/index both report contact twice, then returns toward the admitted path in <=0.02 rad increments.
- Full native bilateral stability, slip, collision and whole-shape lift gates remain mandatory; phone default closure unchanged.
- GPU0 stays excluded; folder retries share our GPU2 with free-memory protection and publish both real failure cameras.
