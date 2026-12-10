# ml/: BLE indoor localization engine (Phase 3)

This package trains and evaluates the room-classification and X/Y-regression models, then exports the joblib bundle
that the backend loads in `MODEL_MODE=trained`. Results: `MODEL_CARD.md`. Data facts: `ML_DATASET_AUDIT.md`.
Test status: `ML_TEST_REPORT.md`.

## Layout

| Path | Purpose |
|---|---|
| `src/bleloc/dataset.py` | load, checksum-verify and validate the raw dataset; anchor-position parser (no `eval`) |
| `src/bleloc/features.py` | `FeatureBuilder`: missing-value strategy, indicators, optional extended features (fit on training rows only) |
| `src/bleloc/predictor.py` | `LocalizationPredictor`: dict-in / dict-out inference API with an input-validation policy |
| `src/bleloc/baselines.py` | nearest-anchor and trilateration baselines |
| `src/bleloc/models.py` | KNN / Random Forest / XGBoost / MLP builders and hyperparameter grids |
| `src/bleloc/evaluation.py` | splits (device, position, random), metrics, ECE |
| `src/bleloc/robustness.py`, `smoothing.py` | synthetic perturbations; MA / EMA / Kalman smoothers |
| `src/bleloc/eda.py`, `train.py`, `figures.py` | EDA, full training pipeline, result figures |
| `src/bleloc/backend_assets.py` | writes the backend mapping JSON and the dataset floor JSON from the verified data |
| `configs/default.json` | seed, splits, grids, robustness levels |
| `reports/` | figures, metrics, experiment tables, training log |
| `artifacts/` | `localization_model.joblib` + `model_metadata.json` |

## Setup (Windows PowerShell, tested with Python 3.12.4)

```powershell
cd ml
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install --no-deps -e .
```

The specification targets Python 3.11. Only 3.12.4 was available, so the code has **not been run on 3.11**.

## Dataset (manual download, required)

1. Open https://data.mendeley.com/datasets/3v9mcsvcd2/1 (DOI 10.17632/3v9mcsvcd2.1, CC BY 4.0) in a browser and download all files. The site uses a browser challenge, so scripted downloads are blocked.
2. Unzip the files into `backend/data/raw/mendeley_3v9mcsvcd2/`. The result is 11 CSVs plus `APS_Positions.txt`. This path is gitignored.
3. Every load verifies the SHA-256 of each file against the published checksums and fails on a mismatch.

## Reproduce (from `ml/`)

```powershell
$RAW = "..\backend\data\raw\mendeley_3v9mcsvcd2"
.\.venv\Scripts\python.exe -m bleloc.eda --raw $RAW                                   # EDA figures + stats
.\.venv\Scripts\python.exe -m bleloc.train --raw $RAW --config configs\default.json   # training + export (~30-40 min on a laptop CPU)
.\.venv\Scripts\python.exe -m bleloc.figures --raw $RAW                               # result figures
.\.venv\Scripts\python.exe -m pytest -q                                               # ML tests
.\.venv\Scripts\python.exe -m bleloc.backend_assets --raw $RAW --backend ..\backend   # backend mapping + floor JSON
```

The seed is fixed at 42. Training is deterministic up to library threading. The bundle checksum is written to
`artifacts/model_metadata.json`.

## Use the exported model

```python
import joblib
bundle = joblib.load("artifacts/localization_model.joblib")   # load ONLY trusted, locally produced bundles (pickle)
pred = bundle["predictor"].predict({"WAP1": -85, "WAP11": -76, "WAP12": -93, "WAP13": -87})
# {'x': ..., 'y': ..., 'room_id': '16', 'confidence': 0.., 'confidence_kind': 'calibrated_probability'}
```

Input policy:
- Anchors that are absent, set to `None`, or set to `-105` count as "not detected".
- These inputs raise `InvalidInputError`: an unknown anchor id, a non-numeric value, a NaN or inf value, a value outside [-127, 0], or input where every anchor is missing.
- Dictionary key order does not matter.

## Run the backend with the trained model

```powershell
cd ..\backend
.\.venv\Scripts\python.exe -m pip install -r requirements-trained.txt
.\.venv\Scripts\python.exe -m pip install --no-deps -e ..\ml
.\.venv\Scripts\python.exe scripts\prepare_dataset.py --raw data\raw\mendeley_3v9mcsvcd2\104D.csv --mapping data\mappings\mendeley_3v9mcsvcd2.json --out data\processed\replay_104D.jsonl
$env:MODEL_MODE="trained"; $env:MODEL_PATH="..\ml\artifacts\localization_model.joblib"
$env:DATASET_PATH="data\processed\replay_104D.jsonl"; $env:FLOOR_PATH="data\floors\mendeley_3v9mcsvcd2_floor.json"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

`104D` is one of the three **held-out test devices**, so the replay shows predictions on a device the model never saw.
The replay follows source row order (reference points in label order). It is **not** a real walking trajectory.
