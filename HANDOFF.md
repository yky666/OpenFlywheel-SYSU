Wuji2.2 full native gate rejects zero-load contact events using original 1e-6 Ns. V15 left first-touch latch lost index load during settling and stops before right approach.
Added opt-in bounded 3 mrad/frame closure recovery toward nominal closed targets when loaded contact is lost; maintain the same closure during verification/regrasp. Native displacement/tilt/collision gates unchanged. V16 will compare 15/30/50 mrad initial preload on GPUs1–3. GPU0 released. Full native and standard QA pending.
Focused regression imports are lint-clean; 82 focused tests passed before import-only cleanup.
