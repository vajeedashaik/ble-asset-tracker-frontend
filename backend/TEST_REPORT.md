# TEST_REPORT - Backend & Data Engineering (Junior 2)

- **Date:** 2026-12-07
- **Code commit under test:** `ff24944fef6244e8fe41d5d091975bbd6d1d9e10` (this report + `evidence/` are added in the following commit; final handoff hash is given in the submission message)
- **Environment:** Linux 6.18 (sandbox), **Python 3.12.3** (spec targets 3.11 - **NOT RUN on 3.11**), fresh venv from `requirements.txt` in a clean `git clone`
- **Pinned deps:** fastapi 0.165.2, uvicorn 0.55.0, pydantic 2.14.4, pandas 3.1.2, python-dotenv 1.2.4, joblib 1.6.0, pytest 9.2.0, httpx 0.29.0
- **Commands:** `python -m pytest -q` (61 passed, 1 deprecation warning from Starlette about httpx), then 5 more full runs (all 61 passed, 3.7 s each - no flakiness observed); `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000`; `python scripts/demo.py`
- Mock-mode results below validate **plumbing only**; no accuracy, latency or confidence is claimed anywhere.

## Results
| ID | Procedure (automated test unless noted) | Expected | Actual | Status | Evidence |
|---|---|---|---|---|---|
| B01 | Clean clone + fresh venv, start Uvicorn per README; `test_b01_health_docs_and_frozen_routes` | /health and /docs respond; readiness + model mode accurate | `/health` -> `{"status":"ok","model_mode":"mock","dataset_ready":true}`; `/docs` HTTP 200; all 8 frozen routes in openapi.json. Note: Swagger UI loads its JS/CSS from a CDN, so *browser rendering* needs internet - **not rendered in a browser (NOT RUN)** | PASS (HTTP level) | evidence/b01_startup.txt |
| B02 | `test_b02_prepare_twice_identical_and_raw_unchanged` | identical records, source refs kept, raw unchanged | byte-identical JSONL x2, SHA256 of raw unchanged, source_row gap at dropped row 9 | PASS | evidence/pytest_output.txt |
| B03 | `test_b03_*`, `test_normalize_rssi_rules` | missing column fails clearly; invalid reported; sentinel -> null | error names `rssi_a2`; counts sentinel 4 / non_numeric 1 / out_of_range 1; sentinel -> JSON `null`, never 0 | PASS | same |
| B04 | `test_b04_adapter_receives_rssi_only...` (canary labels 999/"TRUTH-LEAK") | adapter sees RSSI only; no truth in response | adapter calls == RSSI maps exactly; no `true_`/canary in any asset | PASS | same |
| B05 | `test_b05_*` (every route, limits 0/1001/abc, 201, unknown asset/route) | contract fields/types; 422/404 envelope; no NaN | all fields/types as contract; envelope `{"error":{"code","message"}}`; no NaN/Infinity; null RSSI serialised as `null` | PASS | same |
| B06 | `test_b06_*` | 503 on start; readiness false; no silent mock | missing dataset -> 503 `dataset_unavailable`, health `degraded`; trained + missing bundle -> 503 `model_unavailable`, health `model_mode:"trained"`, no assets; illustrative floor refused in trained mode | PASS | same |
| B07 | `test_b07_*` (engine, gather x3; API, 4 threads) | one worker; increasing sequence; no duplicate processing | exactly 1 worker task; sequences 1..N; adapter called N times | PASS | same |
| B08 | `test_b08_*`, `test_pause_resume_reset_flow_via_api`, demo | no commits after pause; resume w/o skip/dup | count/cursor unchanged over 2 intervals; resumed run gives A1 = -60..-67 in order, sequences 1..8 | PASS | same + evidence/demo_output.txt |
| B09 | `test_b09_*`, `test_b09b_*` (thread barrier) | no stale commit after reset; idle; empty | reset returns while inference blocked; nothing committed after release; also safe when a new run starts before the old inference returns | PASS | same |
| B10 | `test_b10_*` | exactly 3 observations; completed; no loop | 3 records, seq 1-3, still 3 after waiting; `start` on completed stays completed | PASS | same |
| B11 | `test_b11_*` (history cap 3, alert cap 2) | bounded; latest kept; chronological | history seq [4,5,6]; alerts seq [3,5] (ids a-2, a-3) | PASS | same |
| B12 | `test_b12_*` | exactly 2 alerts for U-R-R-U-R; unknown no trigger; reset clears | 2 alerts; unknown-room cases 0; repeats deduped; default (no restricted) 0; reset empties | PASS | same |
| B13 | `test_b13_*` (NaN, conf 2.0, exception, None; API) | rejected; error visible; API responsive | status `error`, nothing committed, health/floor still 200, reset -> idle; log has exception type only, not message | PASS | same |
| B14 | `test_b14_*` (engine + app lifespan) | worker cancelled and awaited; no orphans | worker task done+cancelled, no live `replay-worker` task left; Uvicorn graceful shutdown log in evidence | PASS | same + evidence/b01_startup.txt |
| B15 | needs ML lead's trained bundle + verified anchor mapping | predictions via unchanged API, trained label accurate | no bundle supplied. `TrainedAdapter` logic only unit-tested with a **fake** bundle (not a B15 result) | **BLOCKED** | - |

## Other mandatory items
| Item | Status | Detail |
|---|---|---|
| Dataset audit of real datasets | **BLOCKED** | sandbox cannot resolve data.mendeley.com / zenodo.org / archive.ics.uci.edu - see DATASET_REPORT.md. Tooling verified on a synthetic fixture only |
| Final integration gate with frontend (ports 8000 + 8501) | **BLOCKED / NOT RUN** | frontend not available; trained model unavailable |
| Screen recording / screenshots of end-to-end UI flow | **NOT RUN** | no UI. A terminal demo transcript is provided instead (evidence/demo_output.txt) |
| Python 3.11 run | **NOT RUN** | sandbox has 3.12.3 only |
| Windows PowerShell commands in README | **NOT RUN** | written but not executed on Windows |

## Test-quality check (mutation spot-checks, done by hand on a scratch copy)
Deliberately broke the code to confirm tests can fail: label leak to adapter -> B04 fails; alert dedupe removed -> B12 fails;
unbounded history -> B11 fails; start not idempotent -> B07 fails; NaN accepted -> adapter tests fail; reset without worker cancel
and generation guard -> **initially NOT caught** (B09 passed because a second status guard hid it), so `test_b09b` was added and
now fails against that mutation. All six mutations are detected by the current suite.

## Known limitations
In-memory state; one asset; mock output is a hash of RSSI (illustrative); real data and trained model unverified; Swagger UI needs CDN access
to render; first replay record is processed immediately on start (then one per interval).
