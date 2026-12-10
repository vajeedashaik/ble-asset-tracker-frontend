# ML test report (ML01–ML35)

Status values:
- **PASS**: executed and passed in this run.
- **FAIL**: executed and failed.
- **NOT RUN**: not executed. A test that was not executed is never reported as PASS.

Environment: Windows 11, Python 3.12.4 (3.11 not tested), numpy 2.5.5, scikit-learn 1.10.0, xgboost 3.4.1.
Run date: 2026-12-10 (UTC).

## Suite results (actual runs)

| Suite | Command | Result |
|---|---|---|
| ML | `ml> .venv\Scripts\python.exe -m pytest -q` | **37 passed** (65 s) |
| Backend | `backend> .venv\Scripts\python.exe -m pytest -q` | **66 passed**, 1 warning (63 s). Includes the 3 B15 tests with the real bundle and 2 dataset-floor tests. |
| Frontend | `> .venv\Scripts\python.exe -m pytest -q` | **55 passed**, 2 warnings (32 s) |
| Training | `python -m bleloc.train ...` | completed, exit 0, log `reports/train_log.txt` |
| Live system | backend `MODEL_MODE=trained` + Streamlit, driven via HTTP and Playwright | see ML27–ML29 |

## Requirement matrix

| ID | Requirement | Status | Evidence |
|---|---|---|---|
| ML01 | Dataset availability | PASS | `test_ml01_ml02_real_dataset_schema_and_checksums`; all 12 SHA-256 values match the published ones |
| ML02 | Schema validation | PASS | same test; the header is checked for exact equality in `load_dataset` |
| ML03 | Anchor ordering | PASS | `test_ml03_anchor_order_stable_and_matches_positions`, `test_ml03_order_independent_of_csv_column_order` |
| ML04 | Missing RSSI | PASS | `test_ml04_missing_values_fixed_and_indicators`, `test_missing_key_none_and_sentinel_are_equivalent` |
| ML05 | Invalid input | PASS | `test_ml05_invalid_input_rejected` (7 cases: non-numeric, bool, NaN, inf, > 0, < -127, non-mapping input) |
| ML06 | Data leakage | PASS | `test_ml06_no_target_or_device_information_in_features`. Features are built from WAP columns only. |
| ML07 | Split integrity | PASS | `test_ml07_split_integrity`, `test_assert_disjoint_raises`. `train.py` asserts disjointness at runtime for the device, CV and position splits. |
| ML08 | Preprocessing leakage | PASS | `test_ml08_median_fitted_on_training_only`. The scaler sits inside the sklearn Pipeline, which is fit per fold. |
| ML09 | Nearest-anchor baseline | PASS | `test_ml09_nearest_anchor_uses_strongest_anchor`. Real result: acc 0.770, mean error 3.99 m. |
| ML10 | Trilateration baseline | PASS | `test_ml10_trilateration_recovers_position_with_ideal_path_loss`, `test_trilateration_underdetermined_falls_back_to_centroid`. Real result: mean error 4.37 m; 17.7 % of samples had too few anchors. |
| ML11 | KNN training | PASS | `test_ml11_ml12_reproducible_results_recorded`. Test acc 0.910, mean error 2.18 m. |
| ML12 | Random Forest training | PASS | same test. Test acc 0.925, mean error 2.07 m. |
| ML13 | Room classification | PASS | `test_ml13_ml14_ml25_output_matches_backend_schema`, `test_ml22_ml25_ml30_real_bundle_dict_api` (room within the 14 known ids) |
| ML14 | Coordinate regression | PASS | same tests; all outputs finite |
| ML15 | Confidence validation | PASS | `test_ml15_unavailable_confidence_when_model_has_no_probabilities`. Real bundle reports `calibrated_probability` in [0, 1]. ECE 0.046 → 0.020 after calibration. |
| ML16 | Missing-anchor robustness | PASS | `test_ml16_drop_observed_keeps_one_anchor` plus the experiment in `results.json` (SYNTHETIC) |
| ML17 | Noise robustness | PASS | `test_ml17_noise_only_on_observed_and_clipped` plus the experiment (SYNTHETIC) |
| ML18 | Temporal smoothing | PASS | `test_ml18_smoothing_constant_input_and_reset` (MA/EMA/Kalman), `test_smoothing_state_is_per_asset`. The evaluation uses SIMULATED trajectories only. |
| ML19 | Model serialization | PASS | `test_ml19_bundle_layout_and_checksum` (keys, sha256 equal to metadata) |
| ML20 | Model deserialization | PASS | `test_ml20_ml21_fresh_process_load_matches_training_predictions` (separate Python subprocess) |
| ML21 | Prediction consistency | PASS | same test (50 parity rows recorded at export time) and `test_ml21_repeated_predictions_are_bit_identical`. See the defect note below. |
| ML22 | Anchor input permutation | PASS | `test_ml22_insertion_order_does_not_matter`, and the real-bundle reversed-dict check in `test_ml22_ml25_ml30_real_bundle_dict_api` |
| ML23 | Unknown anchor | PASS | `test_ml23_unknown_anchor_rejected` (InvalidInputError). The backend also rejects unknown anchors (`test_trained_adapter_rejects_unknown_anchor_and_bad_bundle`). |
| ML24 | All anchors missing | PASS | `test_ml24_all_missing_is_controlled_error` |
| ML25 | Backend compatibility | PASS | output keys and types match `validate_prediction`. B15 runs through the real `TrainedAdapter`. |
| ML26 | Backend B15 | PASS | `backend/tests/test_trained_bundle.py::test_b15_trained_mode_real_bundle_end_to_end`: 146 held-out 104D records (every 10th), room accuracy 0.938 |
| ML27 | API integration | PASS | `test_b15_backend_prediction_matches_direct_predictor`: per record, API output equals direct `predictor.predict`. Live run: `/health` returned `{"status":"ok","model_mode":"trained"}` and `/assets` returned trained predictions. |
| ML28 | Frontend integration | PASS | `evidence/ML28_dashboard_trained_mode.png`: live Streamlit dashboard showing trained-mode predictions, dataset anchors and calibrated confidence |
| ML29 | Replay lifecycle | PASS | Live check against the trained backend: stop → paused (history unchanged 42 → 42 over 3 s), start → running, reset → idle with empty assets. Backend suite lifecycle tests also pass. |
| ML30 | Ground-truth isolation | PASS | API items contain no `true_*` fields (B15). Predictions differ from labels (B15). The predictor output has exactly 5 keys. |
| ML31 | No silent mock fallback | PASS | `test_b15_invalid_model_path_fails_explicitly` (corrupt bundle gives degraded health and 503 `model_unavailable`). Existing `test_b06_trained_mode_missing_model_503_no_silent_mock` also passes. |
| ML32 | Coordinate frame | PASS | `backend/tests/test_dataset_floor.py`: floor anchors equal the published APS positions, and every reference point is inside the bounds. Truth-vs-prediction plot: `reports/figures/results/04_10_truth_vs_prediction.png`. |
| ML33 | Inference benchmark | PASS | `reports/metrics/latency_benchmark.json`: shipped bundle, 1000 samples, median 124.2 ms, P95 137.3 ms, on the dev laptop only |
| ML34 | Regression testing | PASS | backend 66 passed, frontend 55 passed (see table above) |
| ML35 | Clean-clone reproducibility | **NOT RUN** | Fresh clone → install → download → train → test was not executed end to end. The dataset needs a manual browser download, and training takes about 27 min. Steps are documented in `ml/README.md`. |

## Defects found and fixed during this run

1. **Rows with zero visible anchors were used in training and testing.** The predictor rejects that input and the backend drops it. Fixed in `train.py`: 6 rows are excluded and the count is logged. The model was retrained.
2. **Identical predictions differed in the last float bit.** The cause was Random Forest parallel tree reduction with `n_jobs=-1`, which gave 8 distinct outputs over 40 identical calls. Fixed: `predictor.single_threaded()` forces `n_jobs=1` at construction and on unpickle. This was verified at 1 distinct output over 40 calls, and a regression test was added. It also halved single-sample latency (239 → 124 ms).
3. **B15 timed out.** A full 1452-record replay takes about 180 s at roughly 0.12 s per sample. The test now uses every 10th record.

## Not run / not claimed

- 1D-CNN (optional P2): **NOT RUN**. No deep-learning framework is installed; it was not attempted.
- Python 3.11: **NOT RUN**. Only 3.12.4 is available.
- ESP32 / Raspberry Pi / any embedded target: **NOT RUN**. No performance claim is made.
- Real-motion smoothing: **NOT RUN**. The dataset is stationary, so only SIMULATED trajectories were evaluated.
