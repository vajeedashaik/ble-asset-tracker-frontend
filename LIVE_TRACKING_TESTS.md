# Live tracking verification · 15 December 2026

Windows, CPython 3.12.4, Bleak 3.1.0, FastAPI 0.165.2, Streamlit 1.41.1, Node 24.16.0 and desktop Chromium 156.0.8078.4. **Physical acceptance is blocked.** No phone, second radio, mobile TLS endpoint or physical position evidence was available. No success claim for a real walk, range, accuracy or 6G.

## Reproduction and evidence

Integrated checkout on `feature/interactive-ble-simulation` at baseline `12a36d5`. Baseline dashboard 72 passed. Initial backend run had 53 passes and 13 temporary-directory access errors. Using a writable dedicated pytest temp directory gave 66 passes. The old default put scenario controls above the floor on [desktop](evidence/live/before-1280.png) and [narrow screens](evidence/live/before-390.png). Live selection now uses the canonical enrolled asset ID within the current browser tab. The replay cache and simulation component remain separate.

Run in PowerShell from the integrated root. Use a fresh dedicated pytest temp path for each run. Browser checks use an isolated loopback instance with no real devices.

```powershell
# D · existing dashboard, replay integration and Node simulation tests
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --basetemp=.venv\dashboard-temp
# R · receiver tests in their own environment
.\receiver\.venv\Scripts\python.exe -m unittest discover -s receiver
# B · existing backend and live API/estimator tests
Set-Location backend
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --basetemp=.venv\final-test-tmp
# W · start disposable service here
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8018 --no-access-log
```

In a second terminal from the integrated root, use an installed Playwright and matching Chromium. The run here used the local Playwright 1.65.0 module through `NODE_PATH` and the cached Chromium executable through `TEST_CHROME`. For a clean browser harness installation use the first three lines. No npm install is needed by the live website.

```powershell
npm.cmd install --prefix .venv\qa --ignore-scripts --no-audit --no-fund playwright@1.65.0
$env:NODE_PATH = (Resolve-Path .venv\qa\node_modules).Path
.\.venv\qa\node_modules\.bin\playwright.cmd install chromium
$env:TEST_SITE = "http://127.0.0.1:8018"
node tests/js/live.browser.cjs
```

D **72 passed**, B **73 passed** with one Starlette TestClient deprecation warning, R **6 passed**, W **passed**. A second backend environment installed from pinned requirements passed `pip check` and all seven live tests. The launcher used a separate clean receiver environment with the locked Windows wheels. Python 3.11 and the mobile browsers were not run. [Receiver tests](receiver/test_receiver.py), [API tests](backend/tests/test_live.py), [Playwright procedure](tests/js/live.browser.cjs) and [operator procedure](DEMO.md).

In two W runs the same Node monotonic clock measured **546 ms and 757 ms** from completion of both synthetic batch requests to observing both dashboards updated. These loopback polling observations exclude sensor collection and dwell. They cannot establish venue performance. The design target is roughly two seconds after confirmation.

| ID | Check and observed outcome | Result |
|---|---|---|
| T01 | D and B preserved replay endpoints, controls, histories, mock warnings and simulation engine | PASS |
| T02 | R and B rejected bad codes/UUIDs and classified missing, denied, busy and off. Real local diagnostic and approved receiver returned Bluetooth off and a waiting asset. Other hardware faults used doubles. | PASS software |
| T03 | R and B rejected unrelated callbacks, no fabricated readings or zone | PASS |
| T04 | R and B rejected malformed input, counted equal values with new sequences and ignored duplicates | PASS |
| T05 | B required two stations, cadence, reference, reversal and holdouts before estimating | PASS |
| T06 | B checked −52 versus −79, a spike, ties, alternating leads, dwell and restricted rearming | PASS |
| T07 | B, R and W withdrew estimates, aged readings, discarded queued data and restored connectivity | PASS |
| T08 | R cancelled ten scanners. W stopped and restarted ten video streams, checked stopped tracks, reloaded a viewer and ended the session | PASS software |
| T09 | B and W isolated sessions, streams, two enrolled assets, selection and roles | PASS |
| T10 | B rejected cross-session writes, expired codes and role violations. W rendered a markup alias as text | PASS |
| T11 | B rejected prior streams after source switch. W held a BLE snapshot across a completed mode change and verified the camera view cleared the UUID and showed no RSSI | PASS |
| T12 | B rejected unrelated, expired and foreign tags and tested overlap. W decoded real QR pixels using a synthetic camera and exercised denial | PASS software |
| T13 | B returned null position for two stations, invalid separation and expired readings | PASS |
| T14 | W checked width overflow at 360×800, 390×844, 430×932, 768×1024, 844×390, 1280×720, 1440×900 and 640×360. Keyboard Enter, Escape and emulated touch worked. Physical touch, projector and actual 200% zoom remain unchecked | PASS layouts / NOT RUN hardware |
| T15 | Clean backend, static page and JS served, fresh ASGI app returned 401 for old credentials. No production bundle step. Mobile HTTPS requires operator infrastructure | PASS local / BLOCKED mobile |
| B01 | R matched mixed-case authorized UUID only. Two actual nearby transmitters unavailable | BLOCKED physical |
| B02 | Stop only Android advertising, verify both expire while connected | BLOCKED |
| B03 | Restore the same advertising set and require fresh support | BLOCKED |
| B04 | B rejected wrong stream and retained one-station signal. Actual credential swap and dropout pending | BLOCKED physical |
| P01 | Join two Windows laptops and Safari while Android advertises | BLOCKED |
| P02 | Local WinRT reported disabled. No verified repeated Android readings | BLOCKED |
| P03 | Three BLE A → B → A passes with independent arrival times and per-station dBm | BLOCKED |
| P04 | Stop, restore and remove one receiver during a physical walk | BLOCKED |
| P05 | Three optical passes, obscured tag and restricted checkpoint with phone viewer | BLOCKED |
| P06 | Only two planned anchors, no survey or validation set | NOT RUN |

All current screenshots show automated fixtures. No invitation, visual token, face or credential is included.

| State | Desktop | Narrow Chromium |
|---|---|---|
| Default | [1280](evidence/live/default-1280.png) | [390](evidence/live/default-390.png) |
| Disconnected stations | [1280](evidence/live/offline-1280.png) | [390](evidence/live/offline-390.png) |
| Two signal traces | [1280](evidence/live/signal-1280.png) | [390](evidence/live/signal-390.png) |
| Expired observations | [1280](evidence/live/stale-1280.png) | [390](evidence/live/stale-390.png) |
| Visual checkpoint | [1280](evidence/live/camera-1280.png) | [390](evidence/live/camera-390.png) |

## Adapter and decision contract

**Designed for future IoT and edge integration.** A receiver checks capability, starts one passive [Bleak scanner](https://bleak.readthedocs.io/en/latest/api/scanner.html), validates [advertised UUIDs and RSSI](https://bleak.readthedocs.io/en/latest/backends/index.html), emits observations and stops. The optical adapter uses [secure-context camera access](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia) and local [jsQR 1.4.0](https://github.com/cozmo/jsQR). Video never leaves the station. The tag expires after 12 s and refreshes after 7 s. Two decodes 150 ms to 1.5 s apart are required. A copied beacon UUID or visual code can be replayed physically. The host must check device identity and placement in person.

The API under `/api/v1/live` issues single-use role codes, requires host approval and distinct station leases, then issues a stream via `start`. Each schema v1 batch carries session, generation, station, source and stream. Each sample carries increasing sequence, diagnostic UTC, monotonic sample age and either a binding with integer dBm or an opaque visual token. Synchronize clocks to within three seconds. Limit batches to 32 and drop samples older than 1.5 s at send. The server uses monotonic receipt minus age, keeps at most 60 seconds or 1,200 readings per pair and 100 events, and expires inactive streams after 15 s. Host configuration changes rotate the generation. Stop/restart rotates individual streams, preserving unaffected stations. Exports contain aggregate counts only. Run one process with no replicas.

[Rules](backend/app/live_estimator.py) use 3 s medians, at least three readings per station and at most 2 s skew. Require 12 paired seconds per 15 s stage. Subtract the midpoint A−B median and check the expected direction in at least 80% of paired seconds. Set the lead to at least 6 dB or half the weaker training separation, then check independent visits before enabling zones. Require two seconds of advancing evidence on both sides and use a 3 dB retention margin. An unsupported zone clears immediately. Observations go stale at 5 s and lost at 15 s. Only a confirmed different zone rearms a restricted entry.

A future ESP32 or gateway could use authenticated per-station transport, map device capability and clock quality into a versioned adapter, buffer only fresh observations and deduplicate by generation, stream and sequence at ingress. MQTT or cellular backhaul would use the same decision layer. No cellular protocol was tested. For X/Y first survey at least three non-collinear receivers in one metre-based floor frame, calibrate locally and predefine a spacing-based error limit. Reject stale, ill-conditioned, high-residual and out-of-bounds fixes. Record held-out point count, median and P90 metre error before enabling estimates with uncertainty. This build never supplies coordinates.
