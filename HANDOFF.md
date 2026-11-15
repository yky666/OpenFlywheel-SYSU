## 2026-11-15 Latch each body finger after contact during cylindrical wrap
- Three native power wraps failed at 467/484/506 frames: little finger pushed the bottle beyond 10 mm before thumb opposition. No right approach occurred; full native task and standard QA remain unpassed.
- Cylindrical contact-latched mode retains the screened final alignment but freezes each digit on native contact while the others continue closing. Collision, body-speed, displacement and tilt limits remain unchanged.
- Right outer-palm endpoint checks with all three held-left postures pass CPU geometry only. Next run three native contact-latched wraps on GPUs 1–3, then connect real twist/release/place and independent QA. GPU0 remains released; private bottle x=0.
- Validation: prior prop regression suite 28/28; new mode recheck pending. Global repo check still lacks qc_lerobot from web export. Videos and exact failed-result status publish through r2s.
