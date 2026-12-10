import json
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.helpers import BadAdapter, FIXTURES, ScriptedAdapter, make_settings

ASSET_KEYS = {"asset_id", "floor_id", "observed_at", "source_timestamp", "x", "y", "room_id", "confidence",
              "confidence_kind", "source", "model_mode", "rssi", "sequence"}


def wait_status(c, status, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if c.get("/api/v1/assets").json()["replay_status"] == status:
            return True
        time.sleep(0.01)
    return False


def client(**kw):
    adapter = kw.pop("adapter", None)
    s = make_settings(**kw)
    app = create_app(s, (lambda cfg, floor: adapter) if adapter else None)
    return TestClient(app)


def test_b01_health_docs_and_frozen_routes():
    with client() as c:
        h = c.get("/health")
        assert h.status_code == 200 and h.json() == {"status": "ok", "model_mode": "mock", "dataset_ready": True}
        assert c.get("/docs").status_code == 200
        paths = c.get("/openapi.json").json()["paths"]
    for p, m in [("/health", "get"), ("/api/v1/floor", "get"), ("/api/v1/assets", "get"),
                 ("/api/v1/assets/{asset_id}/history", "get"), ("/api/v1/alerts", "get"),
                 ("/api/v1/replay/start", "post"), ("/api/v1/replay/stop", "post"), ("/api/v1/replay/reset", "post")]:
        assert m in paths[p], (p, m)


def test_b05_every_route_contract_fields_types_and_no_nan():
    with client() as c:
        floor = c.get("/api/v1/floor").json()
        assert floor["coordinate_unit"] == "m" and floor["geometry_source"] == "illustrative"
        assert set(floor["bounds"]) == {"xmin", "xmax", "ymin", "ymax"} and floor["rooms"][0]["polygon"]
        assert c.get("/api/v1/assets").json() == {"items": [], "replay_status": "idle"}
        assert c.post("/api/v1/replay/start").json() == {"replay_status": "running"}
        assert wait_status(c, "completed")
        a = c.get("/api/v1/assets")
        items = a.json()["items"]
        assert len(items) == 1 and set(items[0]) == ASSET_KEYS
        it = items[0]
        assert isinstance(it["x"], float) and isinstance(it["sequence"], int) and it["sequence"] == 11
        assert it["asset_id"] == "demo-01" and it["source"] == "dataset_replay" and it["model_mode"] == "mock"
        assert it["confidence"] is None and it["confidence_kind"] == "unavailable"
        assert it["observed_at"].endswith("Z") and it["source_timestamp"].endswith("Z")
        h = c.get("/api/v1/assets/demo-01/history?limit=5").json()["items"]
        assert [i["sequence"] for i in h] == [7, 8, 9, 10, 11]
        full = c.get("/api/v1/assets/demo-01/history?limit=1000")
        assert len(full.json()["items"]) == 11
        assert "NaN" not in full.text and "Infinity" not in full.text
        assert '"A1":null' in full.text.replace(" ", "")      # null RSSI serialised as JSON null
        assert c.get("/api/v1/alerts?limit=50").json() == {"items": []}
        assert c.post("/api/v1/replay/reset").json() == {"replay_status": "idle"}
        assert c.get("/api/v1/assets").json()["items"] == []
        assert c.get("/api/v1/assets/demo-01/history").json() == {"items": []}   # configured asset, no history yet


@pytest.mark.parametrize("url", ["/api/v1/assets/demo-01/history?limit=0", "/api/v1/assets/demo-01/history?limit=1001",
                                 "/api/v1/assets/demo-01/history?limit=abc", "/api/v1/alerts?limit=0", "/api/v1/alerts?limit=201"])
def test_b05_invalid_limits_return_422_envelope(url):
    with client() as c:
        r = c.get(url)
    assert r.status_code == 422
    body = r.json()
    assert set(body) == {"error"} and body["error"]["code"] == "validation_error" and body["error"]["message"]


def test_b05_unknown_asset_404_and_unknown_route_envelope():
    with client() as c:
        r = c.get("/api/v1/assets/ghost/history")
        assert r.status_code == 404 and r.json() == {"error": {"code": "asset_not_found", "message": "unknown asset: ghost"}}
        r2 = c.get("/api/v1/nope")
        assert r2.status_code == 404 and r2.json()["error"]["code"] == "not_found"


def test_b06_missing_dataset_returns_503_and_health_not_ready(tmp_path):
    with client(dataset_path=tmp_path / "missing.jsonl") as c:
        h = c.get("/health").json()
        assert h["dataset_ready"] is False and h["status"] == "degraded"
        r = c.post("/api/v1/replay/start")
        assert r.status_code == 503 and r.json()["error"]["code"] == "dataset_unavailable"
        assert c.get("/api/v1/assets").json()["replay_status"] == "idle"


def test_b06_trained_mode_missing_model_503_no_silent_mock(tmp_path):
    with client(model_mode="trained", model_path=tmp_path / "none.joblib") as c:
        h = c.get("/health").json()
        assert h == {"status": "degraded", "model_mode": "trained", "dataset_ready": True}
        r = c.post("/api/v1/replay/start")
        assert r.status_code == 503 and r.json()["error"]["code"] == "model_unavailable"
        assert c.get("/api/v1/assets").json() == {"items": [], "replay_status": "idle"}
        f = c.get("/api/v1/floor")                     # default FLOOR_PATH is illustrative -> not served as real geometry
        assert f.status_code == 503 and f.json()["error"]["code"] == "floor_unavailable"


def test_b06_trained_mode_serves_only_dataset_geometry(tmp_path):
    fl = json.loads((FIXTURES / "floor_illustrative.json").read_text())
    fl["geometry_source"], fl["rooms"] = "dataset", []
    p = tmp_path / "floor.json"
    p.write_text(json.dumps(fl))
    with client(model_mode="trained", model_path=tmp_path / "none.joblib", floor_path=p) as c:
        f = c.get("/api/v1/floor")
        assert f.status_code == 200 and f.json()["geometry_source"] == "dataset" and f.json()["rooms"] == []


def test_b07_concurrent_start_via_api_single_worker():
    ad = ScriptedAdapter()
    with client(adapter=ad) as c:
        with ThreadPoolExecutor(4) as ex:
            res = list(ex.map(lambda _: c.post("/api/v1/replay/start").json()["replay_status"], range(4)))
        assert all(r in ("running", "completed") for r in res)
        assert wait_status(c, "completed")
        seq = [i["sequence"] for i in c.get("/api/v1/assets/demo-01/history?limit=1000").json()["items"]]
    assert seq == list(range(1, 12)) and len(ad.calls) == 11


def test_pause_resume_reset_flow_via_api():
    with client(replay_interval_seconds=0.05) as c:
        assert c.post("/api/v1/replay/start").json()["replay_status"] == "running"
        time.sleep(0.12)
        assert c.post("/api/v1/replay/stop").json()["replay_status"] == "paused"
        n = len(c.get("/api/v1/assets/demo-01/history").json()["items"])
        time.sleep(0.15)
        assert len(c.get("/api/v1/assets/demo-01/history").json()["items"]) == n
        assert c.post("/api/v1/replay/start").json()["replay_status"] == "running"
        assert wait_status(c, "completed")
        assert c.post("/api/v1/replay/reset").json()["replay_status"] == "idle"
        assert c.get("/api/v1/alerts").json()["items"] == []


def test_b13_api_stays_responsive_after_invalid_prediction():
    with client(adapter=BadAdapter({"x": float("nan"), "y": 1.0})) as c:
        c.post("/api/v1/replay/start")
        assert wait_status(c, "error")
        assert c.get("/health").status_code == 200 and c.get("/api/v1/floor").status_code == 200
        assert c.get("/api/v1/assets").json() == {"items": [], "replay_status": "error"}
        assert c.post("/api/v1/replay/reset").json()["replay_status"] == "idle"


def test_alert_through_api_and_mock_replay_is_deterministic():
    runs = []
    for _ in range(2):
        with client(restricted_room_ids=frozenset({"R2"})) as c:
            c.post("/api/v1/replay/start")
            assert wait_status(c, "completed")
            items = c.get("/api/v1/assets/demo-01/history?limit=1000").json()["items"]
            runs.append([(i["x"], i["y"], i["room_id"]) for i in items])
            for i in items:
                assert 0 <= i["x"] <= 10 and 0 <= i["y"] <= 8 and "true_x" not in i
            for al in c.get("/api/v1/alerts").json()["items"]:
                assert al["message"] == "Entered restricted zone R2" and al["type"] == "zone_violation"
    assert runs[0] == runs[1]


def test_b14_app_shutdown_while_running_is_clean():
    c = client(replay_interval_seconds=5.0)
    with c:
        c.post("/api/v1/replay/start")
        time.sleep(0.1)
        eng = c.app.state.engine
        task = eng._task
    assert task is not None and task.done()                # cancelled and awaited by lifespan shutdown
