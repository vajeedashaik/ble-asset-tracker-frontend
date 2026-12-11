"""End-to-end check against the REAL backend (backend/ in this repo), not a stub.

Starts `uvicorn app.main:app` from backend/ with its own virtual environment (backend/.venv) in MOCK mode on a free
local port, drives the replay through the frontend ApiClient, and renders the dashboard with AppTest. Skipped when
backend/.venv does not exist. Mock positions are illustrative; this proves integration, not localization accuracy.
"""
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
import requests
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
PY = BACKEND / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
sys.path.insert(0, str(ROOT))
from api_client import ApiClient  # noqa: E402

pytestmark = pytest.mark.skipif(not PY.exists(), reason="backend/.venv not found; create it to run integration tests")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def backend_url():
    port = _free_port()
    env = dict(os.environ, MODEL_MODE="mock", REPLAY_INTERVAL_SECONDS="0.1", RESTRICTED_ROOM_IDS="R2",
               DATASET_PATH="data/fixtures/replay_fixture.jsonl", ASSET_ID="demo-01")
    proc = subprocess.Popen([str(PY), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
                            cwd=BACKEND, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}"
    try:
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            try:
                if requests.get(url + "/health", timeout=1).ok:
                    break
            except requests.RequestException:
                time.sleep(0.2)
        else:
            pytest.fail("backend did not become healthy within 30 s")
        yield url
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()


def _wait_status(client, wanted, timeout=15.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        res = client.assets()
        if res.ok and res.data["replay_status"] == wanted:
            return res
        time.sleep(0.1)
    pytest.fail(f"replay did not reach {wanted!r}")


def test_all_routes_pass_frontend_contract_validation(backend_url):
    c = ApiClient(backend_url)
    assert c.replay_reset().data == {"replay_status": "idle"}
    for name, res in [("health", c.health()), ("floor", c.floor()), ("assets", c.assets()),
                      ("history", c.history("demo-01")), ("alerts", c.alerts())]:
        assert res.ok, f"{name}: {res.error_code} {res.error_message}"
    assert c.health().data["model_mode"] == "mock"
    assert c.history("no-such-asset").error_code == "asset_not_found"  # 404 envelope parsed


def test_replay_lifecycle_through_client(backend_url):
    c = ApiClient(backend_url)
    c.replay_reset()
    assert c.replay_start().data["replay_status"] == "running"
    assert c.replay_start().data["replay_status"] == "running"  # idempotent
    done = _wait_status(c, "completed")
    asset = done.data["items"][0]
    assert asset["asset_id"] == "demo-01" and asset["model_mode"] == "mock" and asset["source"] == "dataset_replay"
    hist = c.history("demo-01", 1000).data["items"]
    assert [h["sequence"] for h in hist] == list(range(1, len(hist) + 1))
    assert hist[-1]["sequence"] == asset["sequence"]
    assert c.replay_start().data["replay_status"] == "completed"  # no auto-loop
    assert c.replay_reset().data["replay_status"] == "idle"
    assert c.assets().data["items"] == [] and c.alerts().data["items"] == []
    assert c.history("demo-01").data["items"] == []


def test_pause_stops_updates(backend_url):
    c = ApiClient(backend_url)
    c.replay_reset()
    c.replay_start()
    time.sleep(0.35)
    assert c.replay_stop().data["replay_status"] == "paused"
    seq = c.assets().data["items"][0]["sequence"]
    time.sleep(0.4)
    assert c.assets().data["items"][0]["sequence"] == seq
    assert c.replay_start().data["replay_status"] == "running"
    _wait_status(c, "completed")
    c.replay_reset()


def test_dashboard_shows_values_matching_api(backend_url, monkeypatch):
    c = ApiClient(backend_url)
    c.replay_reset()
    c.replay_start()
    api_asset = _wait_status(c, "completed").data["items"][0]
    for k in ("API_BASE_URL", "DEMO_FIXTURES", "POLL_SECONDS"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("API_BASE_URL", backend_url)
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
    at.query_params["mode"] = "replay"  # the Simulation Lab is the default page now
    at.run()
    assert not at.exception
    rows = at.dataframe[0].value
    row = rows[rows["ID"] == api_asset["asset_id"]].iloc[0]
    assert row["X (m)"] == f"{api_asset['x']:.2f}" and row["Y (m)"] == f"{api_asset['y']:.2f}"
    assert row["Seq"] == str(api_asset["sequence"]) and row["Model mode"] == "mock"
    assert row["Source"] == "dataset_replay"
    warnings = " ".join(w.value for w in at.warning)
    assert "not ML inference" in warnings and "ILLUSTRATIVE" in warnings
    assert not at.error  # every route succeeded
    # Restricted room R2 triggered zone-violation alerts validated by ApiClient and displayed in Alerts tab
    api_alerts = c.alerts(50).data["items"]
    assert len(api_alerts) >= 1 and all(a["type"] == "zone_violation" for a in api_alerts)
    assert "Entered restricted zone R2" in warnings
    c.replay_reset()


def test_trained_mode_missing_model_integration_no_silent_mock():
    """Start the real backend in trained mode without a bundle: verify degraded health, 503 floor/start, no mock fallback."""
    port = _free_port()
    env = dict(os.environ, MODEL_MODE="trained", MODEL_PATH="", DATASET_PATH="data/fixtures/replay_fixture.jsonl",
               ASSET_ID="demo-01")
    proc = subprocess.Popen([str(PY), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
                            cwd=BACKEND, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}"
    try:
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            try:
                if requests.get(url + "/health", timeout=1).ok:
                    break
            except requests.RequestException:
                time.sleep(0.2)
        else:
            pytest.fail("trained-mode backend did not start within 30 s")
        c = ApiClient(url)
        h = c.health()
        assert h.ok and h.data == {"status": "degraded", "model_mode": "trained", "dataset_ready": True}
        f = c.floor()
        assert not f.ok and f.status_code == 503 and f.error_code == "floor_unavailable"
        s = c.replay_start()
        assert not s.ok and s.status_code == 503 and s.error_code == "model_unavailable"
        a = c.assets()
        assert a.ok and a.data == {"items": [], "replay_status": "idle"}
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
