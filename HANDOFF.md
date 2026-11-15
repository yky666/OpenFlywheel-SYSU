## 2026-11-15 Temporarily release GPU0
- GPU0 main reservation released to classmates; stop stale legacy waiters that could reclaim it. GPUs1-3 remain assigned to this user.
- Dispatch reads the explicit run GPU policy; legacy shared-GPU0 launcher fails before reservation when GPU0 is excluded.
- Bench cup stays on GPU1; phone/folder share our own GPU2 with >=11 GiB start and 4 GiB free-memory stop; same-user towel jobs use GPU3.
- Original native/QA criteria unchanged; all completed debug videos continue publishing.
