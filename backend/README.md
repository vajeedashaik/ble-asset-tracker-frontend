# Backend & Data Engineering - 6G-Ready Smart Asset Tracker (PoC)

FastAPI service that **replays recorded BLE RSSI records** and serves predicted asset locations to the dashboard
(integration contract v1). No hardware, cloud, Docker or credentials. Local-only binding (`127.0.0.1`).

> **MOCK MODE IS ILLUSTRATIVE.** Positions in `model_mode: "mock"` are a deterministic hash of the RSSI input inside a
> fixture floor. They are **not ML inference and carry no accuracy, latency or confidence claim.** A `trained` label
> only appears when the ML lead's model bundle is actually loaded.
> The service is a production-oriented PoC, **not** production-certified; nothing here is hardware-validated.

## Layout
```
backend/app/{main,config,schemas,dataset,model_adapter,replay,store,alerts,errors}.py
backend/scripts/{audit_dataset,prepare_dataset,demo}.py
backend/data/fixtures/        synthetic FIXTURE (raw_fixture.csv, mapping, floor, replay_fixture.jsonl)
backend/data/raw|processed/   gitignored (real datasets go here, never committed)
backend/tests/   DATASET_REPORT.md   TEST_REPORT.md   evidence/
```

## Setup (Windows PowerShell)
```powershell
cd backend
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```
(Tested on Python 3.12.3 on Linux; 3.11 is the target - re-run the tests there. See TEST_REPORT.md.)

## Run
```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
# Swagger: http://127.0.0.1:8000/docs     Health: http://127.0.0.1:8000/health
```
Frontend reads `API_BASE_URL` (default `http://127.0.0.1:8000`) and polls every 2 s.

## One-command demo (starts its own server, MOCK mode)
```powershell
python scripts/demo.py --port 8000
```
Walks reset -> start -> pause (verifies no new records) -> resume -> completed -> alerts -> reset, prints PASS/FAIL.

## Tests
```powershell
python -m pytest -q
```

## Configuration (`.env`, all optional)
| Variable | Default | Meaning |
|---|---|---|
| DATASET_PATH | data/fixtures/replay_fixture.jsonl | canonical replay JSONL |
| FLOOR_PATH | data/fixtures/floor_illustrative.json | floor metadata (used in `trained` mode only) |
| MODEL_MODE | mock | `mock` or `trained` |
| MODEL_PATH | (empty) | trusted local `.joblib` bundle, `trained` mode only |
| REPLAY_INTERVAL_SECONDS | 2 | seconds between replayed records |
| HISTORY_LIMIT / ALERT_LIMIT | 1000 / 200 | in-memory capacity (state is lost on restart) |
| RESTRICTED_ROOM_IDS | (none) | comma-separated room ids that raise alerts |
| ASSET_ID | demo-01 | the single demo asset id |

## Dataset workflow
```powershell
python scripts/audit_dataset.py data/raw/<file>.csv --out audit.md          # read-only, assumes nothing
# write a source-column mapping (see data/fixtures/mapping_fixture.json), then:
python scripts/prepare_dataset.py --raw data/raw/<file>.csv --mapping <mapping>.json --out data/processed/replay.jsonl
# set DATASET_PATH=data/processed/replay.jsonl
```
Rules enforced: no imputation/scaling/augmentation; sentinels -> `null` (never 0); invalid/out-of-range RSSI -> `null`
and counted in `*.report.json`; rows with no valid RSSI dropped with reason; no fabricated timestamps/sessions; no
timestamps -> replay in row order and labelled `NON-CHRONOLOGICAL`; labels (`true_*`) stay separate from `rssi`;
`source_row` = 1-based data-row number. **The real datasets have NOT been audited yet - see DATASET_REPORT.md (BLOCKED).**

## API (contract v1, unchanged)
`GET /health` `GET /api/v1/floor` `GET /api/v1/assets` `GET /api/v1/assets/{id}/history?limit=1..1000`
`GET /api/v1/alerts?limit=1..200` `POST /api/v1/replay/{start|stop|reset}`. Errors: `{"error":{"code","message"}}`
(404 unknown asset, 422 invalid input, 503 missing dataset/model/floor).
Sample asset (mock fixture run): `{"asset_id":"demo-01","floor_id":"floor-1","observed_at":"2026-12-07T10:00:00.000Z","source_timestamp":"2026-01-01T10:00:10.000Z","x":5.19,"y":7.46,"room_id":"R2","confidence":null,"confidence_kind":"unavailable","source":"dataset_replay","model_mode":"mock","rssi":{"A1":null,"A2":-60.0,"A3":-68.0},"sequence":6}`

## Model integration (for the ML lead) - PROPOSED, needs confirmation
Adapter interface: `predict(rssi: dict[str, float | None]) -> Prediction(x, y, room_id, confidence, confidence_kind)`.
Set `MODEL_MODE=trained`, `MODEL_PATH=<bundle>.joblib`. **Only trusted local bundles** (joblib = pickle = code execution).
Bundle = `dict` with keys `anchor_ids` (ordered list), `preprocessing`, `version`, `coordinate_frame`, and `predictor`
(object with `.predict(rssi_dict) -> {x, y, room_id, confidence, confidence_kind}`; it owns all scaling/imputation).
The backend passes only the RSSI map (ordered by `anchor_ids`, missing anchors = `None`), rejects unknown anchors, and
rejects NaN/inf, confidence outside [0,1] or inconsistent `confidence_kind`. The backend env must also have the libraries
needed to unpickle the model (e.g. scikit-learn) - they are deliberately not in `requirements.txt`.
In `trained` mode `/api/v1/floor` is served only from a `FLOOR_PATH` file with `geometry_source: "dataset"`;
illustrative geometry is never presented as real (503 `floor_unavailable`). There is no silent fallback to mock.

## Behaviour notes / decisions to confirm
- `start` after `completed`/`error` is a no-op returning the current status; call `reset` to run again (no auto-loop).
- Sequence numbers restart at 1 after `reset`. `observed_at` has millisecond precision.
- Unknown room (`null`) never triggers an alert and does not change the remembered room.
- `/alerts` and `/history` return the most recent N, oldest -> newest.
- `/health.status` is `ok` when dataset and model are ready, else `degraded`.
- The configured `ASSET_ID` is "known" (empty history) before replay; any other id -> 404.
- Extra env vars beyond the spec list: `MODEL_PATH`, `RESTRICTED_ROOM_IDS`, `ASSET_ID`.

## Known limitations
In-memory state (lost on restart); single worker; one demo asset; mock positions are not meaningful; real dataset,
trained model and frontend integration are NOT yet verified (see TEST_REPORT.md: BLOCKED / NOT RUN).

Handoff commit hash: see TEST_REPORT.md.
