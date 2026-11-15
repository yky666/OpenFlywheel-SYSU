## 2026-11-15 Avoid premature startup memory cancellation
- Right-side phone retry was cancelled during USD import, before any native episode, by the steady-state 2 GiB memory guard despite later 14 GiB free. Record it as a resource interruption.
- Use a separate 512 MiB startup floor until the native contact ledger has its first payload, then retain the existing 2 GiB running floor. No other GPU process is signalled.
- Main and serial native cup trials continue. Folder preload candidate waits on owned GPU1. GPU0 stays excluded.
- Native full-task success and standard QA remain pending; full repository checks still report missing qc_lerobot in the web checkout.
