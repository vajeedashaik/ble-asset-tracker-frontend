# Project Context — 6G-Ready Smart Asset Tracker

> Living handoff document for developers and AI coding agents. Status as reported by the team lead on 10 December 2026. Verify the current repository and evidence before treating implementation claims as confirmed.

## 1. Project identity

**Title:** 6G-Ready Smart Asset Tracker: AI-Powered Indoor Localization Using BLE and Edge Intelligence

**Core technique:** Multi-anchor Bluetooth Low Energy (BLE) Received Signal Strength Indicator (RSSI) fingerprinting and machine learning, with edge-first inference.

**Event:** READY Innovation Hackathon 2026, organized by IIT Delhi TIH, SRM DEI, AIC SRM and SRM IST (per team handoff).

**Timeline (reported, not independently verified):**
- Model-based design, simulation and PoC: 30 November–16 December 2026.
- First-round evaluation: 17 December 2026.
- Hardware development: 17 December 2026–4 February 2027.
- Final pitch: 5 February 2027.

## 2. Problem statement

Knowing which building contains an asset is easier than determining its exact indoor location. Conventional BLE proximity tracking suffers from unstable RSSI due to walls, furniture, people, multipath and device orientation. Adjacent rooms may be confused. More precise alternatives such as Angle of Arrival (AoA) and Ultra-Wideband (UWB) require specialized infrastructure.

**Research question:** Can commodity BLE hardware and learned building-specific RSSI fingerprints provide finer, more reliable indoor localization than conventional approaches, while remaining practical for edge deployment?

## 3. Objectives and contribution

- Predict room/zone identifiers and metric X/Y coordinates from multi-anchor RSSI.
- Handle missing readings and signal fluctuations.
- Compare nearest-anchor, calibrated trilateration and KNN fingerprinting against learned models.
- Measure accuracy, localization error, robustness, latency and model size.
- Integrate inference with an asset dashboard, history, last-seen information and geofence alerts.
- Support future compact edge deployment and periodic recalibration.

BLE fingerprinting and ML localization already exist. The contribution is the integrated, evaluated low-cost asset-tracking pipeline, with drift-aware validation and edge-first architecture. AoA-like precision is an aspiration, not an established result. No accuracy or improvement claims without measured evidence.

## 4. Architecture

```mermaid
flowchart TD
  T[BLE asset tag] --> A[Fixed BLE receivers / anchors]
  A --> E[Edge aggregator and preprocessing]
  E --> M[Trained localization predictor]
  M --> S[Optional temporal smoothing]
  S --> B[FastAPI backend: state, history, alerts]
  B --> F[Streamlit dashboard]
  D[Verified RSSI dataset] --> R[Dataset replay for software PoC]
  R --> M
  D --> L[Offline training and evaluation]
  L --> M
```

The intended physical system uses BLE tags, ESP32 receivers and a Raspberry Pi or laptop gateway. The software PoC substitutes dataset replay for physical sensing. MQTT, cloud model registry, periodic cloud retraining and multi-site deployment are future architectural extensions, not required for the current PoC.

**6G-ready** means architectural alignment with AI-native edge intelligence, open sensing/positioning interfaces and scalable IoT. BLE is the radio technology; actual 6G connectivity and integrated sensing and communication (ISAC) are not implemented.

## 5. Team ownership and status

| Owner | Domain | Responsibilities | Reported status |
|---|---|---|---|
| Junior 1 | Frontend | Streamlit/Plotly dashboard, map, assets, confidence, history, alerts, replay controls | Completed per lead; latest code/tests not verified here |
| Junior 2 | Backend/data | FastAPI, dataset audit/preparation, replay, model adapter, state, alerts, frontend integration | Completed per lead; latest audit/PR/tests not verified here |
| Team lead | AI/ML | Dataset verification, preprocessing, baselines, training, evaluation, model export, final integration | Current implementation priority |

The earlier backend handoff reported 61 passing automated tests across six runs, B01–B14 passing in mock mode, B15 (real trained model) blocked, real dataset audit blocked by network access, and frontend integration not run. Those are historical results, not proof of the current state. Python 3.12 Linux was tested; Python 3.11 Windows and browser Swagger were not tested at that time.

Historical backend final commit: `7668f8abdb9091e94ee84d661a564a1f43b0a820`; code under test: `ff24944fef6244e8fe41d5d091975bbd6d1d9e10`.

## 6. Repository and collaboration

- Shared repository: https://github.com/Velmathy938/ble-asset-tracker-frontend
- Historical frontend reference: https://github.com/Velmathy938/ble-asset-tracker-frontend/commit/be5ad894b636db4ce1f2a99ff4b066d92f016cfc
- Backend integration branch requested: `feature/backend-integration`.
- ML branch proposed: `feature/ml-localization-engine`.

Inspect the actual default branch, current PRs and latest commits. Do not assume backend changes are merged. Coordinate the integration base if the backend PR remains open. Use a feature branch, or fork and open a draft PR if write access is unavailable. Never overwrite teammates' code, force-push shared history or merge without approval. Do not commit secrets, virtual environments, raw datasets or oversized artifacts without authorization.

## 7. Datasets

| Priority | Dataset | Intended use |
|---|---|---|
| Primary | [Indoor Environment RSSI Bluetooth Dataset (2024)](https://data.mendeley.com/datasets/3v9mcsvcd2/1) | Room classification and X/Y regression; reportedly 15 anchors, 150 reference points, multiple devices and anchor coordinates |
| Supplementary | [UJALoc-BLE-NLOS](https://zenodo.org/records/19076975) | Separate obstacle/NLOS robustness experiments |
| Supplementary | [UCI BLE RSSI Indoor Localization and Navigation](https://archive.ics.uci.edu/dataset/435/ble-rssi-dataset-for-indoor-localization-and-navigation) | Separate fingerprinting and missing-signal benchmarks |

These links and dataset characteristics are inherited from the shortlist; the actual downloads, licenses, schemas and latest audit have not been independently verified in this handoff. Verify before training. Primary data was previously described as averaged RSSI from a school environment; verify averaging, occupancy, session metadata and coordinate units. Do not pool unrelated buildings into one coordinate model or claim cross-building generalization from separate experiments.

Audit actual filenames, checksums, license, rows, feature columns, anchors and coordinates, room labels, device IDs, reference points, timestamps, sessions, sentinels, missing values, duplicates, coordinate frame and floor geometry. Preserve raw files. Share the verified anchor ordering and schema. Do not invent unavailable fields.

## 8. Technology stack

- Frontend: Streamlit, Plotly (verify actual implementation).
- Backend: Python, FastAPI, Uvicorn, Pandas, NumPy, Joblib, Pytest.
- ML: scikit-learn, NumPy, Pandas, SciPy; optional XGBoost and PyTorch.
- Development: VS Code, Git/GitHub, isolated virtual environments; Python 3.11 preferred, subject to verified dependency compatibility.
- PoC state: historical backend uses bounded in-memory deques, not a durable production database.
- Future: ESP32, Raspberry Pi, MQTT/Mosquitto, PostgreSQL or InfluxDB.

## 9. Frozen API integration contract v1

Backend: `http://127.0.0.1:8000`; frontend: port `8501`; polling: every 2 seconds. No WebSocket or MQTT in current contract.

| Method | Route | Purpose |
|---|---|---|
| GET | `/health` | `{status, model_mode, dataset_ready}` |
| GET | `/api/v1/floor` | Floor geometry |
| GET | `/api/v1/assets` | `{items, replay_status}` |
| GET | `/api/v1/assets/{id}/history?limit=1..1000` | Asset history |
| GET | `/api/v1/alerts?limit=1..200` | Zone alerts |
| POST | `/api/v1/replay/start` | Start/resume |
| POST | `/api/v1/replay/stop` | Pause |
| POST | `/api/v1/replay/reset` | Reset |

Replay statuses: `idle`, `running`, `paused`, `completed`, `error`. Replay actions return `{replay_status}`. Errors: `{"error":{"code":"...","message":"..."}}`; 404 unknown asset, 422 invalid input, 503 unavailable dependency. UTC ISO-8601 timestamps; X right/Y up in metres; RSSI in dBm; IDs strings; null means unavailable, never zero; no NaN or infinity in JSON.

Illustrative asset payload (not actual measured output):

```json
{"asset_id":"demo-01","floor_id":"floor-1","observed_at":"2026-12-10T12:00:00Z","source_timestamp":null,"x":2.0,"y":3.0,"room_id":"R1","confidence":null,"confidence_kind":"unavailable","source":"dataset_replay","model_mode":"mock","rssi":{"A1":-65,"A2":null},"sequence":1}
```

Historical backend behavior: no automatic replay loop; completed/error requires reset; sequence restarts at 1; unknown room does not trigger alerts or change remembered room; latest N history/alerts oldest-to-newest; trained mode never silently falls back to mock. Verify these choices against current code. Trained mode floor endpoint historically returns 503 unless geometry is marked `geometry_source: dataset`. Do not invent geometry to bypass this safeguard.

## 10. Agreed ML model bundle

Trusted local Joblib dictionary:

```python
{
    "anchor_ids": [...],
    "preprocessing": ...,
    "version": "...",
    "coordinate_frame": ...,
    "predictor": ...,
}
```

`predictor.predict(rssi_dict)` returns a dictionary containing `x`, `y`, `room_id`, `confidence`, `confidence_kind`. Confirm actual types and allowed values against the backend adapter/schema. All model-specific scaling, imputation and feature transformations occur inside the predictor, exactly once. Store verified anchor ordering in the bundle; dictionary insertion order must not change predictions. Anchor IDs remain pending actual dataset verification. Handle unknown/missing anchors and all-missing input explicitly. Return finite coordinates in the verified coordinate frame. If reliable confidence is unavailable, return null and `unavailable`. Do not use ground truth at inference. Predictor classes must be importable from a fresh process, not only a notebook or `__main__`. Load only trusted Joblib artifacts because deserialization can execute code.

Historical environment variables: `DATASET_PATH`, `FLOOR_PATH`, `MODEL_MODE`, `REPLAY_INTERVAL_SECONDS`, `HISTORY_LIMIT`, `ALERT_LIMIT`, `MODEL_PATH`, `RESTRICTED_ROOM_IDS`, `ASSET_ID`. Inspect current `.env.example` and config before use.

## 11. ML methodology and evaluation

### P0 — Mandatory

1. Verify dataset and backend contract; perform EDA and leakage audit.
2. Define reproducible grouped train/validation/test splits. Prefer day/session holdout where available; evaluate device or spatial/reference-point holdout separately. A random split is diagnostic only. Keep final test untouched during selection.
3. Use per-anchor RSSI and missing indicators; evaluate relative RSSI features. Exclude target-derived columns, location IDs and other leakage sources. Fit all learned transforms on training data only.
4. Implement nearest-anchor and calibrated trilateration where geometry supports them; calibrate on training data only. Implement KNN classification/regression and Random Forest classification/regression.
5. Select model based on accuracy, error, latency, size and reliability. Export trusted bundle and integrate actual inference with backend/frontend.

### P1 — Research improvements

XGBoost, compact MLP, missing-anchor and controlled noise experiments, calibrated confidence, latency and memory benchmarks, optional moving-average/EMA/Kalman smoothing. Evaluate smoothing only on meaningful ordered trajectories; otherwise label simulation explicitly. Reset smoothing state per asset and replay reset.

### P2 — Extensions

1D-CNN (justify anchor ordering), supplementary dataset experiments, quantization, physical edge-device testing and recalibration. Do not delay P0 for these.

### Metrics

- Classification: accuracy, balanced accuracy, macro F1, per-room performance, confusion matrix.
- Regression: Euclidean error in metres, mean, median, RMSE, P90/P95, threshold coverage.
- Robustness: missing anchors, controlled RSSI noise, device/session/day variation where supported.
- Deployment: model size, loading time, median/P95 inference latency, environment and hardware details. Separate model latency from API/replay latency.
- Physical-stage metrics: survey effort, battery life, edge hardware performance. Not established by software replay.

Report actual results only; unsupported metrics are N/A. Distinguish simulated noise from measured environmental variation. Never describe stationary fingerprint replay as a genuine moving trajectory.

## 12. Testing and final acceptance

- Preserve existing frontend/backend tests and rerun them against current code.
- Verify actual dataset audit, feature ordering, split integrity, missing-value behavior and no target leakage.
- Verify model export, clean-process reload, prediction parity, input-order invariance, invalid/all-missing inputs and finite outputs.
- Complete historical B15 using the real trained bundle, not a fake model.
- Run both applications, verify real model predictions reach API and dashboard, and test replay start/stop/reset, history, alerts, confidence, unavailable dependencies and no silent mock fallback.
- Verify floor geometry/coordinate frame alignment; if unavailable, use a clearly labelled verified coordinate visualization only after coordinating contract implications.
- Verify clean-clone reproducibility and record commands, expected/actual outcomes and evidence. Statuses: PASS, FAIL, BLOCKED, NOT RUN. Never mark unexecuted tests as PASS.

Historical backend commands (run from actual backend directory):

```bash
python -m pytest -q
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
python scripts/demo.py --port 8000
```

Inspect actual frontend README for its Streamlit entry point. Do not guess the filename. Inspect audit/prepare scripts for actual CLI arguments.

## 13. Expected deliverables

- Integrated repository with frontend, backend and ML modules.
- Dataset audit, reproducible preprocessing and training scripts, split definitions and evaluation figures.
- Trained model bundle, metadata, checksums, dependency versions and `MODEL_CARD.md`.
- Updated `DATASET_REPORT.md`, `TEST_REPORT.md`, `ML_TEST_REPORT.md`, `FINAL_POC_REPORT.md` and startup instructions (filenames proposed where not already present).
- Measured model comparison, confusion matrix, localization error CDF and robustness plots where supported.
- Working dashboard screenshots/demo recording, draft PR and explicit remaining blockers.

**Definition of done:** Real BLE RSSI dataset replay feeds a genuinely trained localization model; evaluated room and coordinate predictions flow through the backend to the dashboard; applicable tests pass and setup is reproducible. This is a software PoC, not proof of live hardware or 6G operation.

## 14. Applications and future roadmap

Hospitals (pumps, monitors, wheelchairs), warehouses (pallets/tools), campuses/labs (equipment), retail and libraries (stock/carts). Start with a single floor, then scale to multi-floor and multi-site deployment. Future extensions include real BLE calibration, periodic retraining, AoA/UWB or network positioning fusion, and federated learning. Historical indicative hardware estimate: INR 3,400–6,300; verify actual bill of materials and vendor quotes before presenting.

## 15. Agent operating rules and immediate next steps

Treat this as context, not evidence that files or tests exist. Inspect repository, actual data, latest audit, adapter and frontend before implementation. Reuse existing code. Work autonomously through routine debugging and dependency issues; escalate only genuine blockers such as missing access/data or incompatible frozen contracts. Do not invent results, alter contracts silently or expose credentials. Complete P0 first, then optional experiments. Report final working results and evidence rather than generic plans.

Immediate sequence: inspect integrated repo and PRs → verify dataset and anchor IDs → train/evaluate baselines and Random Forest → export compatible bundle → integrate trained mode → execute end-to-end tests → prepare faculty evidence and draft PR.

## 16. Background references

Inherited from pitch deck/handoff; verify before formal citation or numerical claims:
- Sensors 2021, 21(13):4605 — https://doi.org/10.3390/s21134605
- Sensors 2025, 25(22):6946 — https://doi.org/10.3390/s25226946
- Bluetooth indoor localization survey — https://arxiv.org/abs/2404.12529
- ITU-R IMT-2030 framework, Recommendation M.2160 (architectural context).

Vendor accuracy figures are not independent benchmarks. Do not use literature results as our own measured performance.
