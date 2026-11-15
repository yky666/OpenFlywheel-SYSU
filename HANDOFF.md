## 2026-11-15 Latch cylindrical contacts at measured native joint positions
- Three 100 mm low body wraps reached real thumb+middle/ring contact but failed the 10 mm displacement gate before stable acquisition. Higher wraps hit the cap; all nine new failures are retained with actual video and QA status.
- Native HDF5 proves motor targets lead measured finger state by ~20 mrad at first contact. Cylindrical mode now latches measured state on first touch with only 5 mrad bounded preload; other closure modes retain their prior semantics.
- Next run three measured-contact wraps on GPUs 1–3. GPU0 remains released; private bottle x=0. Full twist/release/place controller draft exists only in isolated run dir and is not admitted; full native and standard QA still unpassed.
- Validation pending updated contact and prop regression suite. Missing qc_lerobot in web export still prevents full repository test collection. Public history is synchronized through r2s.
