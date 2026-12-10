# Frontend ↔ Backend integration report

- Date: 2026-12-10 (local IST; evidence timestamps are UTC)
- Branch: `feature/backend-integration`, based on `origin/lynn/backend-frontend-integration` @ `1214606`
- Environment: Windows 11, PowerShell, **Python 3.12.4** (Python 3.11 is not installed on this machine, so the 3.11 target is still NOT RUN)
- Frontend venv (`.venv`): streamlit 1.41.1, plotly 5.24.1, requests 2.32.3, pytest 8.3.4
- Backend venv (`backend/.venv`): fastapi 0.165.2, uvicorn 0.55.0, pydantic 2.14.4, pandas 3.1.2, pytest 9.2.0, httpx 0.29.0
- Model: **mock only**. No trained bundle exists, so everything below is about integration, not localization accuracy.

## Commands run
```powershell
# from the repository root
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q                 # final run: 52 passed in 19.85s

# from backend/
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q                 # final run: 61 passed, 1 warning in 5.73s (first run: 12.08s)

# live run (two terminals, or .\run_all.ps1 -RestrictedRooms R2)
# backend/:  $env:RESTRICTED_ROOM_IDS="R2"; .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
# root:      $env:DEMO_FIXTURES="false"; .\.venv\Scripts\python.exe -m streamlit run app.py --server.port 8501
```
The earlier hang of the backend suite reported in `backend/INTEGRATION_STATUS.md` did not happen here: the full backend suite finished in 12 s.

## Contract compatibility (frontend client vs backend schemas)
| Endpoint | Frontend expects | Backend returns | Status | Fix |
|---|---|---|---|---|
| `GET /health` | `status` str, `model_mode` ∈ {mock, trained}, `dataset_ready` bool | `Health` model, `ok`/`degraded` | Compatible | UI now shows `model_mode` and `dataset_ready` from health. Before, both showed a dash until the first record |
| `GET /api/v1/floor` | floor object, `coordinate_unit` = m | mock: illustrative fixture; trained: 503 `floor_unavailable` unless `geometry_source=dataset` | Compatible, with a UI gap | The UI used to draw no map when this returned 503. It now draws a labelled **coordinates-only** scatter (no invented rooms, anchors or bounds) |
| `GET /api/v1/assets` | `{items, replay_status}`, asset fields incl. `sequence` int | `AssetsResponse` | Compatible | none |
| `GET /api/v1/assets/{id}/history?limit` | `{items}`, 404 envelope | 1..1000, 404 `asset_not_found` | Compatible | none |
| `GET /api/v1/alerts?limit` | `{items}` with `alert_id, asset_id, type, observed_at, message` | 1..200 | Compatible | none |
| `POST /api/v1/replay/{start,stop,reset}` | `{replay_status}` | same; start on `completed`/`error` is a no-op | Compatible, with a UI gap | Start is now disabled on `completed`/`error`, and the UI explains that Reset is needed (no auto-loop) |
| Error envelope | `{"error":{"code","message"}}` | same | Compatible | none |

Verified automatically by `tests/test_integration_backend.py`. It starts the **real** backend with uvicorn on a free port, checks every route against the frontend validators, runs the replay lifecycle and the pause behaviour, and checks that AppTest table values match the API response.

No contract changes were made. `restricted: true` on rooms is still only a frontend extension; the backend floor does not send it, so the restricted rooms set with `RESTRICTED_ROOM_IDS` are not highlighted on the map (alerts still fire).

## Integration fixes and UI changes
1. **Fast failure when the backend is unreachable.** On Windows a refused localhost connect takes about 2.06 s (measured). With one GET retry and 5 endpoints, it took about 24 s before the dashboard showed that the backend was down, and the page looked frozen. `ApiClient` now fails the remaining GETs fast for 1.5 s after a GET finds the backend unreachable. The next poll retries the network. POSTs are never short-circuited.
2. **Sidebar kept in sync.** When the auto-refresh fragment sees a different asset list or replay status, the full app reruns. Before, the selector and the button states were stale until the next click.
3. **Coordinates-only fallback** for trained mode without verified geometry (see table).
4. **Status strip**: data source, backend health, model mode (mock is labelled *illustrative*), dataset readiness, replay status, last refresh. Each colour badge always has a text label.
5. **Selected-asset card**: room, X/Y, sequence, confidence (a dash when unavailable), replay time vs original capture time, and the latest RSSI per anchor as a dot plot. Null readings are listed as "no reading (null, not zero)" and are never drawn as 0.
6. **Tabs** for Assets / History / Alerts (count). A caption under the history path says it joins predictions in replay order and is not a measured trajectory.
7. Identical errors are grouped into one message. The replay state is explained in plain language. The RSSI history chart uses a different marker symbol per anchor, so colour is not the only cue (palette checked with the dataviz validator: all checks pass; CVD warnings are covered by these symbols). A theme is set in `.streamlit/config.toml` (no custom CSS), and the server binds to localhost only.
8. `run_all.ps1` starts both services in separate windows.

## Test results (Phase 2 table, integration-relevant IDs)
| ID | Expected | Actual | Status | Evidence |
|---|---|---|---|---|
| I02 | Dependencies install | Both venvs installed from pinned requirements on **Python 3.12.4** | PASS (3.12); 3.11 NOT RUN | this report |
| I07 | Backend regression | `61 passed, 1 warning in 5.73s` (final run) | PASS | command above |
| I08 | Health accurate | `ok`, `mock`, `dataset_ready=true` shown in the strip | PASS | evidence/I09_integrated_idle.png |
| I09 | Frontend startup | Dashboard loads against the live backend, no traceback | PASS | evidence/I09_integrated_idle.png |
| I10 | Real backend responses consumed | All routes validated by the frontend client in an automated test; live UI driven by the backend | PASS | tests/test_integration_backend.py |
| I11 | Start → asset updates | Sequence and position advanced on 2 s polling | PASS | evidence/I11_integrated_running.png |
| I12 | Pause → updates stop | Automated: no sequence change after pause. Live: paused at seq 5 | PASS | evidence/I12_integrated_paused.png |
| I13 | Reset clears state | Automated: items/history/alerts empty, status idle. Live: sequence restarted at 1, alerts 0 | PASS | tests/test_integration_backend.py |
| I14 | History correct | History tab: 11 records oldest→newest, consecutive sequences (automated) | PASS | tests/test_integration_backend.py |
| I15 | Alerts follow zone rules | `RESTRICTED_ROOM_IDS=R2`: 3 entry alerts on the fixture replay, newest first | PASS | evidence/I15_integrated_alerts.png |
| I16 | Backend unavailable → meaningful error | One grouped `connection_error` message, no fixture fallback; recovers by itself when the backend returns | PASS | evidence/I16_backend_down.png, evidence/I16_backend_recovered.png |
| I17 | Mock visibly labelled | MOCK MODEL banner, "mock (illustrative)" badge, ILLUSTRATIVE geometry label | PASS | all screenshots |
| I19 | Real trained model | No bundle supplied | BLOCKED | n/a |
| I20 | Illustrative geometry not presented as real | ILLUSTRATIVE label above and inside the chart | PASS | evidence/I09_integrated_idle.png |
| I03–I06, I18, I21, I22 | dataset audit/preparation, invalid model path, Swagger in browser, clean-clone reproduction | not part of this change | NOT RUN | n/a |
| F11 | Narrow viewport | At 414 px the status strip and banners stack and stay readable; controls are reachable from the sidebar toggle | PASS (visual) | evidence/F11_narrow_viewport.png |

Integration gate with the trained model: **BLOCKED** (no trained bundle).

## Known limitations
- Everything runs in mock mode with the 10-record synthetic fixture. Positions are a hash of the RSSI values, not localization.
- The first page load with the backend down still takes about 4 s: one GET plus its single allowed retry, at about 2 s each on Windows.
- The RSSI history chart repeats colours after 7 anchors (marker symbols differ). With the real 15-anchor dataset this chart will be crowded; consider small multiples or an anchor filter.
- Restricted rooms are not highlighted on the map, because contract v1 has no restricted flag.
- Python 3.11 has not been tested on this machine.
