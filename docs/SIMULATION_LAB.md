# Simulation Lab

Interactive BLE indoor-localisation simulation for the 6G-Ready Smart Asset Tracker. It shows how the tracking pipeline could work with smartphones and laptops in place of dedicated BLE tags, ESP32 anchors and IoT gateways.

**Everything in the Simulation Lab is simulated.** The floor, the RSSI values, the fingerprint models and every metric come from a synthetic model running in the browser. No result from this mode is a real-world experimental result.

## Where it lives

| Path | Role |
|---|---|
| `simlab/__init__.py` | Declares the Streamlit component (`render_sim_lab()`) |
| `simlab/frontend/engine.js` | Pure simulation + localisation engine (no DOM). Runs in the browser and under Node |
| `simlab/frontend/app.js` | UI controller: SVG floor plan, interaction, panels, pipeline view, guided demo, presentation mode |
| `simlab/frontend/charts.js` | Small canvas charts with hover tooltips (no chart library) |
| `simlab/frontend/worker.js` | Trains the fingerprint models in a Web Worker so the animation never stalls |
| `simlab/frontend/index.html`, `styles.css` | Markup and the "lab paper" theme, shared with `views/theme.py` |
| `tests/js/engine.test.js` | Engine tests (`node --test`) |
| `tests/test_simlab.py` | Runs the engine tests from pytest, checks packaging, honesty labels and mode isolation |

The component talks to Streamlit with the standard component messages (`componentReady`, `setFrameHeight`), so there is no npm build. It makes no network calls: simulation state is completely separate from the backend's replay state, and **no backend endpoint was added or changed**.

## Pipeline

```
Virtual BLE asset ─(advertises every 300 ms)─▶ Virtual anchors ─(scan every scanMs, RSSI)─▶ Wi-Fi ─▶ Gateway
   ─(fresh RSSI vector only)─▶ Localisation engine ─▶ Estimated position ─(gateway Wi-Fi)─▶ Dashboard
```

- An anchor hears the asset only if it is powered on, connected, has Bluetooth on and the packet survives loss and the −100 dBm sensitivity floor.
- An anchor that is not the gateway needs Wi-Fi to forward its observation. A gateway with Wi-Fi off still computes, but its estimate is not delivered to the dashboard.
- The gateway keeps the latest observation per anchor and drops it after `max(1.5 s, 2.5 × scanMs)`.
- The localisation engine receives anchor positions and RSSI only. The true position is used afterwards, and only to score the error.

## Radio model

`RSSI = P1m − 10 · n · log10(d) − walls × wallLoss + N(0, σ)`, with `σ = sqrt(σ_asset² + σ_anchor² + σ_env²)`.

| Parameter | Default | Where |
|---|---|---|
| `P1m` (Tx power at 1 m) | −59 dBm | per device |
| `n` (path-loss exponent) | 2.2 | Environment |
| Wall loss | 4.5 dB per wall crossed (segment intersection with wall geometry) | Environment |
| Device noise σ | 2 dB | per device |
| Extra environment noise σ | 1 dB | Environment |
| Packet loss | 8 % | Environment |
| Scan interval | 400 ms | per device |
| Random seed | 42 | Environment (same seed + same actions = same run) |

Noise, wall interference, packet loss and temporal smoothing (EMA on RSSI and position) can each be switched off.

## Localisation methods

| Method | Family | Notes |
|---|---|---|
| Strongest anchor | traditional | Position of the loudest anchor |
| Weighted centroid | traditional | Weights `1/d²` from RSSI-derived range |
| RSSI trilateration | traditional | Damped Gauss-Newton on ranges; needs 3 anchors, otherwise falls back to the centroid and is marked *degraded*. Ranges are capped at 75 % of the floor diagonal |
| KNN fingerprinting | simulation-trained ML | k = 5, inverse-distance weighted |
| Random Forest fingerprinting | simulation-trained ML | 24 CART regression trees on x and y; uncertainty = spread of the tree predictions |

**Training data.** A synthetic site survey: grid points every 0.6 m, 2 noisy samples per point, generated with the current anchors, walls and radio parameters (1,840 samples for the default floor). The model stores a signature of anchor IDs and positions, `n`, wall loss, the asset's Tx power and the seed. If any of these change the model is marked *incompatible*, the ML methods return "retrain" instead of an estimate, and it is retrained automatically (or with the Retrain button when auto-retrain is off). A temporary disconnect does not invalidate the model; the anchor is simply missing (−105 dBm) in the feature vector.

The public dataset's trained model is never used for simulated anchors, and simulation-trained models are labelled "Simulation-trained. Not trained on real BLE measurements" wherever they appear.

## Scenarios

| # | Scenario | What it sets |
|---|---|---|
| 1 | Two phones, two laptops | Smartphone 1 asset; Smartphone 2 and Laptop 1 anchors; Laptop 2 anchor + gateway; patrol route |
| 2 | Role reversal | Laptop 1 asset, Smartphone 1 anchor |
| 3 | Anchor failure | Laptop 1 disconnects at t = 9 s and reconnects at t = 24 s |
| 4 | Signal interference | +6 dB noise, 9 dB per wall, 25 % packet loss, sweep route |
| 5 | AI vs traditional | Every method scored on the same observations each inference |
| 6 | Restricted-zone alert | Route into the restricted Server Room |
| 7 | Custom | Opens the Devices tab; everything editable |

Geofence alerts fire on the **estimated** position (what a deployed system knows) after two consecutive inferences inside a restricted room, and record the true room at that moment so false alarms are visible.

## Test mapping (ui.md §16)

Engine tests: `node --test tests/js/engine.test.js`. App tests: `python -m pytest tests`. Browser checks were run with Playwright against a local Streamlit (port 8502) and the existing backend on port 8000.

| # | Requirement | Verified by |
|---|---|---|
| 1 | Every device accepts every role | `every device accepts every role…` |
| 2 | Roles change dynamically | `role reversal at runtime…`; browser: popover swap Laptop 1 → asset demoted Smartphone 1 to anchor and the pipeline view updated |
| 3 | Devices can be repositioned | `devices can be repositioned…`; browser: drag in landscape and portrait (transposed) layouts |
| 4 | Movement updates RSSI | `moving the asset towards an anchor raises its observed RSSI` |
| 5 | RSSI reflects distance and environment | `path-loss model…`, `wall interference toggle…`, `noise toggle…`, `packet loss toggle…`, `same seed…` |
| 6 | Anchor disconnection affects availability | `disconnecting an anchor…`, `anchor with Wi-Fi off…`, `scenario 3…`; browser: guided step 7 showed 2/3 anchors reporting |
| 7 | Estimates independent of ground truth | `localisation functions never see the true position` |
| 8 | Error computed correctly | `reported localisation error equals the Euclidean distance…` |
| 9 | Models compatible with configured anchors | `fingerprint models are invalidated…`, `runtime disconnects keep the model valid…`, `ML algorithm without a trained model…` |
| 10 | Start / pause / resume / stop / reset | `step does nothing unless running…`; browser: clock advanced, froze on pause, resumed, stop + start began a fresh run, reset restored scenario roles |
| 11 | All scenarios work | `all predefined scenarios validate and run`; browser: scenarios 1–7 loaded and produced estimates |
| 12 | Geofence alerts | `restricted-zone alert fires…`, `no alert when no room is restricted`; browser: scenario 6 and guided step 8 raised a Server Room alert |
| 13 | Presentation mode | browser: lab lifted over the page, Live pane only, Devices/Environment hidden, exit restores the frame |
| 14 | Dataset replay still works | existing `tests/test_app.py`, `tests/test_ui_enhancements.py` (now opened with `?mode=replay`); browser: replay page against the backend on :8000 |
| 15 | No synthetic result presented as real | `test_component_bundle_is_complete_and_self_contained`, `test_engine_never_touches_the_public_dataset_or_real_model`, `test_live_ble_mode_is_not_presented_as_operational` |
| 16 | Invalid configurations warn clearly | `invalid configurations produce understandable messages`; browser: Start blocked with two ERROR lines when no gateway/anchors |
| 17 | Existing tests still pass | see results below |

### Results (2026-12-11, this machine)

| Suite | Command | Result |
|---|---|---|
| Simulation engine | `node --test tests/js/engine.test.js` | 26 passed, 0 failed |
| Dashboard (incl. Simulation Lab wrapper) | `.venv\Scripts\python.exe -m pytest -q tests` | 72 passed |
| Backend | `python -m pytest -q` in `backend/` | 63 passed, 1 skipped (`test_trained_bundle.py`: `bleloc` not importable in that interpreter) |
| ML package | `pytest` in `ml/` | NOT RUN as part of this change. It fails to collect without `pip install -e ml`; with `PYTHONPATH=src` 4 tests fail because the bundle was pickled with scikit-learn 1.10 and this machine has 1.7.2. Pre-existing, unrelated to this branch |

`tests/test_integration_backend.py` is skipped when `backend/.venv` does not exist (it does not on this machine); the replay page was checked manually in the browser against the running backend instead.

## Limitations

- **Optimistic ML numbers.** The fingerprint models are trained and evaluated on data from the same path-loss model and the same walls. In a real building, multipath, people, device orientation and antenna differences would make errors larger. Treat the comparison chart as a demonstration of the method, not as an accuracy claim.
- **Simple propagation.** Log-distance path loss with a fixed loss per wall; no multipath, fading correlation, body shadowing or BLE channel hopping.
- **Movement** follows straight lines between points. Predefined routes go through doors; tap-to-move and custom waypoints may cross walls.
- **One moving asset** per simulation; assigning the asset role to another device demotes the previous asset to an anchor.
- **Latency** is the in-browser compute time of the localisation step. Browsers coarsen timers, so very fast methods show "< 0.1 ms". It excludes radio and network delays.
- **Fullscreen.** The Streamlit component iframe cannot request fullscreen itself. Presentation mode pins the iframe over the whole page and asks the page for fullscreen; if the browser refuses, press F11.
- **State is per browser tab** and is not saved; reloading the page restarts the lab.
- **Live BLE mode** is a placeholder. No real Bluetooth communication is implemented.

## Screenshots

Captured with Playwright from the running app (desktop 1440 × 900, mobile 390 × 844) in [`docs/screenshots/`](screenshots/):
desktop overview (01), pipeline and charts (02), anchor failure (03), geofence alert (04), AI vs traditional (05), guided demo (06), validation errors (07), presentation mode (08), Dataset Replay in the new theme (09), Live BLE placeholder (10), device configuration (11), environment and model card (12), and mobile header, floor, metrics and pipeline (13–16).
