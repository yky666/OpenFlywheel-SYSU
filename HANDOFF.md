## 2026-11-15 Certify actual motor commands and preserve controlled stops
- Feedback lift now certifies each bias-compensated, bounded motor command, rather than an unexecuted velocity-lead waypoint.
- Rejected previews leave controller state unchanged; native collision/contact and original motor limits stay mandatory.
- Add cooperative stop-request.json handling and rendered recorder regression, because Kit SIGINT bypassed final RGB flush.
- Interrupted cup has telemetry only and is explicitly unqualified; folder rejected next lift step, phone pivot trial running.
