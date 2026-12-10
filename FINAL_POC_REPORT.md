# Final PoC report: BLE asset tracker with a trained localization engine

All figures below come from actual runs. Sources: `ml/reports/metrics/results.json`, `ml/reports/metrics/latency_benchmark.json`,
`ml/ML_TEST_REPORT.md`. Anything not executed is marked NOT RUN.

## 1. Objective

The goal is to locate a BLE-tagged asset indoors (room plus X/Y) from the RSSI of fixed anchors. Results are served through the
frozen v1 FastAPI contract and shown live on the Streamlit dashboard, using a model trained and evaluated on a real public dataset.

## 2. Dataset

*Indoor Environment Dataset Based on RSSI Collected with Bluetooth Devices* (Mendeley `3v9mcsvcd2` v1,
DOI 10.17632/3v9mcsvcd2.1, CC BY 4.0).
- Contents: 15,881 rows, 15 anchors, 11 receiver devices, 14 rooms, 160 reference points, on one floor.
- Gaps: no timestamps and no room polygons. The coordinate unit is not stated, so it is treated as metres.
- Missing data: 71.6 % of RSSI cells are the -105 "not detected" sentinel.

Full audit: `ml/ML_DATASET_AUDIT.md`. The raw files are not committed; download instructions are in `ml/README.md`.

## 3. Architecture

```
raw CSVs ──bleloc.dataset (checksums, schema)──► bleloc.train ──► artifacts/localization_model.joblib (+ model_metadata.json)
                                                                        │ (trusted local joblib)
104D.csv ──backend/scripts/prepare_dataset.py──► replay JSONL ──► backend ReplayEngine ──► TrainedAdapter ──► LocalizationPredictor
                                                                        │                                   (dict RSSI → x, y, room, confidence)
                                     backend/data/floors/*_floor.json ──► /api/v1/floor          /api/v1/assets, history, alerts
                                                                                                         │
                                                                                         Streamlit dashboard (port 8501)
```

- Preprocessing lives only inside the predictor. The backend passes the raw RSSI dict, so features are never computed twice.
- The API contract is unchanged. Trained mode uses the existing `confidence_kind = calibrated_probability`.

## 4. Models evaluated (primary test: 3 held-out devices, unseen during training, tuning and selection)

| Model | Room acc | Macro-F1 | Mean err (m) | P90 (m) |
|---|---:|---:|---:|---:|
| Nearest anchor | 0.770 | 0.745 | 3.99 | 6.89 |
| Trilateration (fitted log-distance) | 0.676 | 0.641 | 4.37 | 7.86 |
| KNN | 0.910 | 0.898 | 2.18 | 3.93 |
| Random Forest | 0.925 | 0.917 | 2.07 | 3.69 |
| XGBoost | 0.930 | 0.923 | 2.11 | 3.81 |
| MLP | 0.924 | 0.914 | 2.13 | 3.76 |
| **Final: RF, calibrated** | **0.924** | **0.916** | **2.07** | **3.69** |

Other scenarios:
- **Unseen reference positions** (RF): acc 0.912, mean error 2.63 m.
- **Random-row split:** diagnostic only, because repeated fingerprints leak between train and test. Not a performance claim.

Synthetic robustness:
- Removing 1 observed anchor per sample: RF acc 0.793, mean error 3.10 m.
- Adding 5 dB noise: RF acc 0.835, mean error 2.55 m.

Smoothing on SIMULATED trajectories: EMA(0.5) cuts jitter from 2.55 to 1.80 m and mean error from 2.00 to 1.89 m.

## 5. Selected model and justification

Random Forest (room classifier with sigmoid calibration, plus an X/Y regressor), using a fixed -110 dBm fill for missing values.

The selection rule was fixed before testing and uses cross-validation only:
1. Keep the families within 0.01 macro-F1 and 0.15 m mean error of the best. That left RF, XGBoost and MLP.
2. Among those, prefer the simplest in the order KNN → RF → MLP → XGB.

Calibration cut the expected calibration error from 0.046 to 0.020 on the held-out devices.

**Trade-off, stated plainly:** the RF bundle is 39.4 MB and takes 124 ms per single-sample prediction on the dev laptop. MLP (0.5 MB, ~2 ms) and XGBoost (1.5 MB, ~8 ms) are near-equivalent on cross-validation. The rule did not weigh size or latency. For a constrained target, a re-run with a size- or latency-aware rule is recommended. Swapping models after seeing the test results was deliberately avoided.

## 6. Integration status

| Item | Status |
|---|---|
| Backend `MODEL_MODE=trained` loads the real bundle | Working. B15 passes, and the live `/health` reports `model_mode: trained`. |
| Replay of a held-out device (104D, 1452 records) | Working. Prepared with `scripts/prepare_dataset.py` and the committed mapping. |
| Dataset floor geometry | Published anchors and bounds only, with `rooms: []`. No room boundaries were invented. |
| Frontend shows real predictions | Working. See `evidence/ML28_dashboard_trained_mode.png`. |
| Invalid or missing model | Fails explicitly with 503 `model_unavailable` and no mock fallback. |

### Startup (trained mode)

See `ml/README.md` → "Run the backend with the trained model". After that, start the frontend from the repo root with
`.\.venv\Scripts\python.exe -m streamlit run app.py` and open http://127.0.0.1:8501.

The model bundle is **not committed** because of its size (39 MB). Reproduce it with `python -m bleloc.train`. The expected
sha256 is in `ml/artifacts/model_metadata.json`.

## 7. Test results

| Suite | Result |
|---|---|
| ML | 37 passed |
| Backend | 66 passed, including real-bundle B15 |
| Frontend | 55 passed |

ML01–ML34 PASS. ML35 (clean-clone reproducibility) is NOT RUN. Details: `ml/ML_TEST_REPORT.md`.

## 8. Limitations

- One floor, one collection campaign and 11 receiver phones. There is no cross-day or cross-building validation.
- The dataset is stationary. Real motion, latency under load and smoothing on real walks were not measured.
- There are no room polygons, so the dashboard shows a coordinate scatter with anchors and no floor plan.
- The replay order is source row order (reference points in sequence). It is not a real trajectory.
- Python 3.11 was not tested (3.12.4 only). The optional 1D-CNN was not run.

## 9. Hardware deployment readiness

**Not ready, and not measured.** No ESP32 or Raspberry Pi tests were run, and no edge performance is claimed. The current RF bundle (39 MB, about 124 ms on a laptop CPU) is a poor fit for constrained hardware. MLP or XGBoost would be the starting point. Real anchors and receivers would also need a site survey and re-training.

## 10. Future improvements

1. Re-select with a size- and latency-aware rule (MLP or XGBoost), or distil the RF into a smaller model.
2. Collect timestamped walking data to validate smoothing, and add an online EMA/Kalman stage to the backend.
3. Add room polygons from a real floor plan, so the dashboard can draw rooms and check alert geometry.
4. Run on-device latency and memory benchmarks before any edge deployment.
5. Add a clean-clone CI job (ML35) that uses a small cached copy of the dataset.
