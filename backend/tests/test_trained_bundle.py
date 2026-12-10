"""B15: backend trained mode with the REAL exported bundle (ml/artifacts/localization_model.joblib).

Skipped (reported as NOT RUN) when the bundle, the processed replay file or the trained-mode
dependencies (scikit-learn, bleloc) are absent. Uses real held-out-device replay records.
"""
import json
import math
import time

import pytest
from fastapi.testclient import TestClient

from app.config import BACKEND_DIR
from app.main import create_app
from tests.helpers import make_settings

BUNDLE = BACKEND_DIR.parent / "ml" / "artifacts" / "localization_model.joblib"
REPLAY = BACKEND_DIR / "data" / "processed" / "replay_104D.jsonl"
FLOOR = BACKEND_DIR / "data" / "floors" / "mendeley_3v9mcsvcd2_floor.json"
ROOMS = {"16", "39", "40", "41", "43", "45", "46", "47", "51", "53", "57", "61", "62", "63"}

pytest.importorskip("sklearn")
pytest.importorskip("bleloc")
needs_bundle = pytest.mark.skipif(not (BUNDLE.is_file() and REPLAY.is_file() and FLOOR.is_file()),
                                  reason="real bundle / processed replay / dataset floor not present")
needs_replay = pytest.mark.skipif(not REPLAY.is_file(), reason="processed replay not present")


STRIDE = 10  # every 10th held-out record (~146, spanning all rooms): the RF takes ~0.12 s per sample


def _subset(tmp_path):
    lines = [ln for ln in REPLAY.read_text(encoding="utf-8").splitlines() if ln.strip()][::STRIDE]
    out = tmp_path / "replay_subset.jsonl"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out, [json.loads(ln) for ln in lines]


def _client(dataset_path, **kw):
    s = make_settings(model_mode="trained", model_path=BUNDLE, dataset_path=dataset_path, floor_path=FLOOR,
                      replay_interval_seconds=0.0, history_limit=2000, **kw)
    return TestClient(create_app(s))


def _wait(c, status, timeout=120.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        st = c.get("/api/v1/assets").json()["replay_status"]
        if st == status:
            return True
        if st == "error":
            return False
        time.sleep(0.05)
    return False


@needs_bundle
def test_b15_trained_mode_real_bundle_end_to_end(tmp_path):
    path, truth = _subset(tmp_path)
    with _client(path) as c:
        assert c.get("/health").json() == {"status": "ok", "model_mode": "trained", "dataset_ready": True}
        f = c.get("/api/v1/floor").json()
        assert f["geometry_source"] == "dataset" and f["rooms"] == [] and len(f["anchors"]) == 15
        assert c.post("/api/v1/replay/start").status_code == 200
        assert _wait(c, "completed")
        items = c.get("/api/v1/assets/demo-01/history?limit=1000").json()["items"]
    assert len(items) == len(truth) > 100  # subset fits inside the 1000-item history window
    assert items[-1]["sequence"] == len(truth)
    window_truth = truth
    b = f["bounds"]
    for it in items:
        assert it["model_mode"] == "trained" and it["source"] == "dataset_replay"
        assert it["confidence_kind"] == "calibrated_probability" and 0.0 <= it["confidence"] <= 1.0
        assert it["room_id"] in ROOMS
        assert math.isfinite(it["x"]) and math.isfinite(it["y"])
        assert b["xmin"] <= it["x"] <= b["xmax"] and b["ymin"] <= it["y"] <= b["ymax"]
        assert not {"true_x", "true_y", "true_room_id"} & set(it)
    # Real model, not ground truth echoed back: some predictions must differ from the labels.
    exact = sum(it["x"] == t["true_x"] and it["y"] == t["true_y"] for it, t in zip(items, window_truth))
    assert exact < len(items)
    acc = sum(it["room_id"] == t["true_room_id"] for it, t in zip(items, window_truth)) / len(items)
    print(f"B15 held-out device 104D replay (every {STRIDE}th record): room accuracy {acc:.3f} over {len(items)} records")
    assert acc > 0.5  # sanity floor only; the evaluated metrics live in ml/reports


@needs_bundle
def test_b15_backend_prediction_matches_direct_predictor(tmp_path):
    import joblib
    bundle = joblib.load(BUNDLE)  # trusted local artifact produced by ml/ in this repo
    path, recs = _subset(tmp_path)
    direct = [bundle["predictor"].predict(r["rssi"]) for r in recs]
    with _client(path) as c:
        c.post("/api/v1/replay/start")
        assert _wait(c, "completed")
        items = c.get("/api/v1/assets/demo-01/history?limit=1000").json()["items"]
    assert len(items) == len(direct)
    for it, d in zip(items, direct):
        assert it["room_id"] == d["room_id"] and it["confidence_kind"] == d["confidence_kind"]
        assert it["x"] == pytest.approx(d["x"], abs=1e-6) and it["y"] == pytest.approx(d["y"], abs=1e-6)
        assert it["confidence"] == pytest.approx(d["confidence"], abs=1e-9)


@needs_replay
def test_b15_invalid_model_path_fails_explicitly(tmp_path):
    bad = tmp_path / "corrupt.joblib"
    bad.write_bytes(b"not a joblib file")
    s = make_settings(model_mode="trained", model_path=bad, dataset_path=REPLAY, floor_path=FLOOR)
    with TestClient(create_app(s)) as c:
        assert c.get("/health").json()["status"] == "degraded"
        r = c.post("/api/v1/replay/start")
        assert r.status_code == 503 and r.json()["error"]["code"] == "model_unavailable"
        assert c.get("/api/v1/assets").json()["items"] == []
