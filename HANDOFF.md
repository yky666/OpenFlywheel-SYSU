## 2026-11-15 Preload the folder thumb before index insertion
- Thumb-first closure showed only 0.001 Ns thumb impulse before the index arrived; after bilateral contact the index pushed the folder forward and the thumb was lost on lift.
- Apply the existing bounded 0.06 rad gradual thumb preload while waiting for index contact. Original native force, slip, contact, motion and whole-object checks stay active.
- Fine coupled cup route passed the full offline mesh sweeps for all 30 pour segments and its entry path; an isolated native candidate is running on GPU3. Other native cup/phone lanes continue.
- GPU0 excluded. Native full-task success and standard QA remain pending.
