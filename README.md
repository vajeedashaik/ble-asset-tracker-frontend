# 6G-Ready Smart Asset Tracker: dashboard + backend (PoC)

The FastAPI site opens **Track** by default. Two foreground Windows receivers listen for the Android beacon. Streamlit still hosts recorded replay and Simulation Lab. “6G-ready” describes architectural intent only. See [DEMO.md](DEMO.md) for the operator checklist and [LIVE_TRACKING_TESTS.md](LIVE_TRACKING_TESTS.md) for measured results, limitations and the adapter contract.

## Presenting at a hackathon

Open the [presenter’s handbook (PDF)](output/pdf/BLE-Presenter.pdf) for the theory, a 90-second demo, practical use cases, a field-test worksheet and 60 viva questions with answers. Page 26 is a one-page stage reference. For shuffled practice questions and an interactive signal comparison, download [BLE-Presenter.html](BLE-Presenter.html) and open it in a browser. It works offline.

## Start here on new Windows computers

Open the [illustrated setup guide (PDF)](output/pdf/BLE-Setup.pdf) before installing anything. For copyable commands and a checklist, download the project using **Code → Download ZIP**, extract it and double-click [BLE-Setup.html](BLE-Setup.html) in the extracted folder. Keep the `docs` folder beside it for all 17 screenshots.

1. **Laptop A** runs the server and first receiver. Keep the full extracted project here.
2. **Laptop B** needs only [Laptop-B.zip](Laptop-B.zip). Transfer and extract that package. It includes a copy of the guide. Install its Python dependencies on B.
3. **Phone 1** advertises in nRF Connect on Android. **Phone 2** joins as a browser viewer.

Use port **8001** for the illustrated live walkthrough. The local link works on A only. Follow step 06 for a private HTTPS link before inviting other devices. For a missing approval request, see steps 09 and 10. The separate Streamlit and replay launch instructions later in this file use port 8000.

## Local live rehearsal

On A open PowerShell in the folder containing `backend`, `receiver`, `simlab` and `run_all.ps1`. Use Python 3.12. Skip the first two lines for an existing installation.

```powershell
py -3.12 -m venv backend\.venv
.\backend\.venv\Scripts\python.exe -m pip install --no-cache-dir -r backend\requirements.txt
.\backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir .\backend --host 127.0.0.1 --port 8001 --workers 1 --no-access-log
```

Open [Track](http://127.0.0.1:8001/live) on that PC. In another terminal, `Invoke-RestMethod http://127.0.0.1:8001/api/v1/live/preflight` should return schema version 1 and `canReuseBeacon` set to true. No frontend build or dataset is needed for live observations. Use a single worker. Restart erases every 90-minute session, grant and observation.

On **both** Windows laptops, from the integrated root, run `.\receiver\bootstrap.ps1` once. If local script execution is restricted, run `py -3.12 -m venv receiver\.venv` followed by `.\receiver\.venv\Scripts\python.exe -m pip install --no-cache-dir -r receiver\requirements.txt`. The receiver uses pinned Bleak 3.1.0 and HTTPX 0.28.1 in its own environment. Choose one command per laptop.

```powershell
# Offline radio check. Enter the host's service UUID. Ctrl+C before starting a station.
.\receiver\.venv\Scripts\python.exe receiver\receiver.py --diagnostic
# Laptop A
.\receiver\.venv\Scripts\python.exe receiver\receiver.py --station lab-a
# Laptop B
.\receiver\.venv\Scripts\python.exe receiver\receiver.py --station lab-b
```

### From first reading to room history

1. Choose **Set up live tracking**. Name the asset and both rooms. If nRF Connect is already advertising, expand **Use an existing nRF Connect beacon** and enter its 128-bit Service UUID. Otherwise copy the generated UUID from **Setup → Source** into **Advertising data → Service UUID** in nRF Connect. Keep the advertiser on with fixed power.
2. In **Setup → Invite**, generate a separate receiver code for each laptop. At each receiver prompt enter the site origin without `/live`, then that laptop's code. Match each request ID and approve within two minutes. For one laptop, use `http://127.0.0.1:8001`. For two laptops or a mobile viewer, use the same [trusted HTTPS origin](#private-https-for-the-four-device-walk) on every device. The Android beacon needs only Bluetooth.
3. Open **Track**. The graph shows the last 30 seconds of actual readings. A higher value, such as −50 compared with −80 dBm, means a stronger signal. Walls, orientation and laptop radios affect the readings. The large number shows a five-second median at the estimated room's receiver, or the strongest receiver while the room is unknown.
4. Open **Setup → Check**. With two laptops, hold the phone still for 15 seconds at each prompt, first at the midpoint, then near A, near B, back at A and back at B. Move before pressing **Start measurement**. If the signals overlap, adjust the placement and repeat. Room calibration also sets proximity when the difference is clear enough.
5. For a single laptop or to refine a particular receiver, expand **Calibrate proximity by receiver**. Select the laptop, measure near it for eight seconds, then measure at the far edge of its room for eight seconds. **Near**, **Medium** and **Far** describe signal relative to that laptop. Each phone needs its own calibration.
6. Expand **Movement history** for last detection, visits and time per room. Only confirmed time counts. **Radar and rooms** and **Receiver details** contain the other views. A mobile browser can join as a viewer using the QR invitation.

The dashboard clears stale signal values after five seconds and shows **Signal Lost** after 15 seconds. With both receivers still connected, restarting the same advertiser restores tracking as fresh readings arrive. A failed receiver needs a new code and room calibration. Stop the advertiser, press Ctrl+C on each receiver, stop any cameras and choose **End session** when done. This clears the session and its movement history. Close the server with Ctrl+C.

### Private HTTPS for the four-device walk

Use an existing approved HTTPS origin proxying `/live`, `/live/static/` and `/api/v1/live/` to the same instance, preserving Host and the HTTPS scheme. Alternatively use an approved private network IP, a DNS name resolving to it on all devices, and a matching already-trusted certificate chain and PEM key outside the repository. From `backend`, replace the loopback server with the following [Uvicorn TLS configuration](https://www.uvicorn.org/settings/#https). It requires venue configuration and was not exercised here.

```powershell
$siteName = Read-Host 'Approved DNS name from the certificate'
$lan = Read-Host 'Approved private IPv4 address of laptop A'
$chain = Read-Host 'Absolute path of full-chain PEM'
$key = Read-Host 'Absolute path of private key PEM'
$site = "https://${siteName}:8443"
Write-Host "$site/live"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host $lan --port 8443 --workers 1 --ssl-certfile $chain --ssl-keyfile $key --no-access-log
```

Use only an isolated trusted LAN for direct binding because it also serves the existing replay API. In another terminal on **each** laptop run `$site = Read-Host 'Shared HTTPS origin including port'` then `Invoke-RestMethod "$site/api/v1/live/preflight"`. Open the printed site on Safari. Resolve Wi-Fi isolation, clock skew or certificate errors with the venue operator, or use an approved private hotspot with working DNS and trust. Keep loopback for single-PC checks if these are unavailable. Never bypass warnings or publish a tunnel. For remote navigation set `LIVE_SITE_URL` on Streamlit to the browser-facing Track URL and `EXPERIMENTS_URL` on FastAPI to the approved Streamlit base. Browser API calls always use the current origin.

## Modes
The tracker’s secondary menu links to Streamlit. Existing Streamlit links `?mode=sim|replay|live` still work.

| Mode | Data | Model | Status |
|---|---|---|---|
| **Simulation Lab** | Virtual phones/laptops, synthetic RSSI from a log-distance path-loss model | Traditional methods + KNN / Random Forest trained on a *synthetic* survey of the simulated floor | Working, always labelled SIMULATION |
| **Dataset Replay** | Recorded public BLE dataset, replayed by the backend | Mock or real-data model (backend) | Working, unchanged behaviour |
| **Live tracking** (default) | Matching Windows BLE observations or explicitly selected camera sightings | Calibrated two-zone comparison or checkpoint rules | Software tested. Physical walk pending. X/Y disabled. |

### Simulation Lab
An interactive BLE indoor-localisation simulation that shows how the system could run on smartphones and laptops instead of dedicated tags, ESP32 anchors and gateways. Pipeline: virtual BLE asset → virtual anchors → synthetic RSSI → gateway → localisation engine → estimate → dashboard. The estimate is computed only from the gateway's RSSI observations, never from the true position.

- **Devices**: Smartphone 1/2 and Laptop 1/2 by default (add or remove more). Any device can be Moving asset, Fixed anchor, Gateway + anchor, Gateway only or Inactive; roles change live (tap a device on the floor, or use the Devices tab). Per device: name, type, role, X/Y, Bluetooth, Wi-Fi, power, connection, Tx power @1 m, noise σ, scan interval.
- **Floor**: synthetic 24 × 14 m floor (labelled illustrative, not the dataset layout) with rooms, walls, doors, 1 m grid, 5 m scale bar, coverage rings, true vs estimated position, error line and trails. Drag devices; tap-to-move; predefined routes; custom waypoints; asset speed. Anchors stay fixed while running unless repositioning is enabled. On phones the floor is transposed to portrait so it fills the screen.
- **Radio model**: `RSSI = P1m − 10·n·log10(d) − walls × loss + N(0, σ)` with configurable n, wall loss, noise, packet loss, sensitivity cut-off and a reproducible random seed. Anchors without Wi-Fi cannot forward to the gateway; a gateway without Wi-Fi cannot deliver estimates.
- **Localisation**: strongest anchor, weighted centroid, RSSI trilateration (Gauss-Newton), KNN and Random Forest fingerprinting. The ML models are trained in a web worker on a synthetic survey of the *current* floor + anchors; moving/adding anchors or changing n, wall loss or seed invalidates them (auto-retrain or the Retrain button). The real-dataset model is never used here.
- **Analytics** (all computed from the running simulation): active devices, anchors reporting, availability, packet loss, inference latency (measured in the browser), uncertainty where the method provides one, predicted room, error, RSSI per anchor, geofence alerts; charts for RSSI over time, error over time, actual vs estimated x/y, and per-algorithm error on identical observations.
- **Scenarios** (one click, all editable): 1 two phones + two laptops, 2 role reversal, 3 anchor failure (timeline), 4 interference, 5 AI vs traditional, 6 restricted-zone alert, 7 custom.
- **Presentation mode** lifts the lab over the whole page (and requests browser fullscreen); **Guided demo** walks through 8 steps and hands control to the presenter on any interaction.

Implementation: a Streamlit custom component in `simlab/` (plain HTML/CSS/JS, no new framework, no npm build). The simulation runs entirely in the browser, so its state is isolated from replay state and no backend endpoint was added or changed. Details, design decisions, test mapping and limitations: [docs/SIMULATION_LAB.md](docs/SIMULATION_LAB.md).

## Additional Streamlit setup (Windows PowerShell, Python 3.12.4)
```powershell
# dashboard (repository root)
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env

# Use the backend environment from the live setup above.
```

## Run both (backend :8000, dashboard :8501)
```powershell
powershell -ExecutionPolicy Bypass -File .\run_all.ps1                     # opens two windows
powershell -ExecutionPolicy Bypass -File .\run_all.ps1 -RestrictedRooms R2  # also demo zone alerts
```
Or start them by hand in two terminals:
```powershell
# terminal 1, in backend/
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
# terminal 2, in the repository root
$env:DEMO_FIXTURES="false"; .\.venv\Scripts\python.exe -m streamlit run app.py
```
Open http://127.0.0.1:8501 (dashboard) and http://127.0.0.1:8000/docs (API).

Fixture mode, with no backend (persistent MOCK DATA banner):
```powershell
$env:DEMO_FIXTURES="true"; .\.venv\Scripts\python.exe -m streamlit run app.py
```

## Dataset Replay dashboard
- **Status strip**: data source, backend health, model mode (mock is labelled *illustrative*), dataset readiness, replay status, last refresh.
- **Floor view**: equal-scale metric axes, rooms, anchors and assets. Illustrative geometry is flagged. Out-of-bounds points are flagged, not clipped. If `/floor` is unavailable (trained mode without verified geometry), a labelled **coordinates-only** scatter is shown instead; no geometry is invented.
- **Selected asset**: room, X/Y, sequence, confidence (a dash when unavailable), replay time vs original capture time, and the latest RSSI per anchor. Null readings are listed, never drawn as 0.
- **Tabs**: asset table, history (path + RSSI over sequence), and alerts (newest first, generated by the backend only).
- **Sidebar**: asset selector, Start/Pause/Reset (Reset needs a confirmation tick; Start is disabled after `completed`/`error` until you reset), auto-refresh and its interval. The sidebar follows status changes automatically.

## Environment variables (dashboard)
| Variable | Default | Meaning |
|---|---|---|
| `API_BASE_URL` | `http://127.0.0.1:8000` | Backend base URL |
| `DEMO_FIXTURES` | `false` | `true` reads `fixtures/*.json`. Never a silent fallback on network failure |
| `POLL_SECONDS` | `2` | Initial refresh interval (0.5 to 60); adjustable in the sidebar |

Backend variables (`MODEL_MODE`, `MODEL_PATH`, `DATASET_PATH`, `FLOOR_PATH`, `RESTRICTED_ROOM_IDS`, ...) are listed in [backend/README.md](backend/README.md).

## Tests
```powershell
.\.venv\Scripts\python.exe -m pytest -q            # dashboard, incl. Simulation Lab and end-to-end tests against the real backend
node --test tests/js/engine.test.js                 # Simulation Lab engine only (Node.js 18+; also run by tests/test_simlab.py)
cd backend; .\.venv\Scripts\python.exe -m pytest -q
```
`tests/test_integration_backend.py` starts the real backend with uvicorn (using `backend/.venv`) on a free port. It is skipped if that venv does not exist.

## Contract notes
- Replay endpoint strings live in `api_client.py`. Responses are validated against contract v1 (enums, `[0,1]` confidence, no NaN, metres).
- If a GET finds the backend unreachable, the other GETs in the same refresh fail fast (1.5 s window), so the error appears within a few seconds. POSTs are never short-circuited, and GETs are retried at most once.
- `restricted: true` on a room is an **optional frontend extension** (not in contract v1) used only for the restricted-room legend. The backend does not send it yet.

## Known limitations
- Simulation Lab results are simulation results: the fingerprint models are trained and evaluated on data from the same path-loss model, so their errors are optimistic compared with real buildings. See [docs/SIMULATION_LAB.md](docs/SIMULATION_LAB.md#limitations).
- Trained replay requires the local bundle and dependencies. The backend bundle tests passed in this checkout. Live decisions use independent local measurements and calibration.
- In-memory backend state is lost on restart. Replay uses one demo asset. Live sessions support up to six enrolled assets.
- The RSSI history chart repeats colours after 7 anchors (marker symbols still differ).
- Evidence is in `evidence/`; test status is in `TEST_REPORT.md`, `INTEGRATION_REPORT.md` and `backend/TEST_REPORT.md`.
