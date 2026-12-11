"""Streamlit AppTest checks (F02, F03, F08, F09, F12). Uses a local stub HTTP server as the backend."""
import copy
import json
import os
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
APP = str(ROOT / "app.py")
FIX = ROOT / "fixtures"


def load(name):
    return json.loads((FIX / name).read_text())


def run_app(monkeypatch, **env):
    for k in ("API_BASE_URL", "DEMO_FIXTURES", "POLL_SECONDS"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    at = AppTest.from_file(APP, default_timeout=30)
    at.query_params["mode"] = "replay"  # the Simulation Lab is the default page now
    at.run()
    return at


def all_text(at):
    parts = [e.value for e in at.markdown] + [e.value for e in at.warning] + [e.value for e in at.error] \
        + [e.value for e in at.info] + [e.value for e in at.caption]
    return "\n".join(str(p) for p in parts)


def serve(stub, assets, history=None, alerts=None, health=None):
    stub.set("GET", "/health", 200, health or {"status": "ok", "model_mode": "mock", "dataset_ready": False})
    stub.set("GET", "/api/v1/floor", 200, load("floor.json"))
    stub.set("GET", "/api/v1/assets", 200, assets)
    stub.set("GET", "/api/v1/alerts", 200, alerts or {"items": []})
    for a in assets["items"]:
        stub.set("GET", f"/api/v1/assets/{a['asset_id']}/history", 200, history or {"items": [a]})


def test_fixture_mode_banner_and_values(monkeypatch):  # F02
    at = run_app(monkeypatch, DEMO_FIXTURES="true")
    assert not at.exception
    assert any("MOCK DATA" in w.value for w in at.warning)
    rows = at.dataframe[0].value
    row = rows[rows["ID"] == "demo-01"].iloc[0]
    assert row["X (m)"] == "2.00" and row["Y (m)"] == "3.00" and row["Room"] == "Room 1"
    assert row["Confidence"] == "—"


def test_mock_model_labelled_not_inference(monkeypatch, stub):  # F12 (mock)
    serve(stub, load("assets.json"))
    at = run_app(monkeypatch, API_BASE_URL=stub.url)
    assert not at.exception
    assert any("not ML inference" in w.value for w in at.warning)
    assert not any("MOCK DATA" in w.value for w in at.warning)  # real-backend mode has no fixture banner


def test_trained_labelled_without_accuracy_claims(monkeypatch, stub):  # F12 (trained)
    data = copy.deepcopy(load("assets.json"))
    for a in data["items"]:
        a["model_mode"] = "trained"
    serve(stub, data, health={"status": "ok", "model_mode": "trained", "dataset_ready": True})
    at = run_app(monkeypatch, API_BASE_URL=stub.url)
    assert not at.exception
    text = all_text(at)
    assert "no accuracy or latency claims" in text and "not ML inference" not in text


def test_empty_states(monkeypatch, stub):  # F08
    serve(stub, {"items": [], "replay_status": "idle"})
    at = run_app(monkeypatch, API_BASE_URL=stub.url)
    assert not at.exception
    assert "No assets reported yet" in all_text(at) and "No alerts reported" in all_text(at)


def test_backend_unreachable_shows_error_no_fixture_fallback(monkeypatch):  # F09
    at = run_app(monkeypatch, API_BASE_URL="http://127.0.0.1:1")
    assert not at.exception
    text = all_text(at)
    assert "connection_error" in text and "MOCK DATA" not in text and "demo-01" not in text


def test_503_then_stale_snapshot_then_recovery(monkeypatch, stub):  # F09
    good = load("assets.json")
    serve(stub, good)
    for k in ("API_BASE_URL", "DEMO_FIXTURES"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("API_BASE_URL", stub.url)
    at = AppTest.from_file(APP, default_timeout=30)
    at.query_params["mode"] = "replay"  # the Simulation Lab is the default page now
    at.run()
    assert any("demo-01" in str(v) for v in at.dataframe[0].value["ID"])
    stub.set("GET", "/api/v1/assets", 503, {"error": {"code": "model_unavailable", "message": "loading"}})
    at.run()
    assert not at.exception
    text = all_text(at)
    assert "model_unavailable" in text and "STALE" in text
    stub.set("GET", "/api/v1/assets", 200, good)
    at.run()
    assert "STALE" not in all_text(at)


def test_snapshot_change_updates_table(monkeypatch, stub):  # F03 (data path; timing is a manual check)
    data = copy.deepcopy(load("assets.json"))
    serve(stub, data)
    for k in ("API_BASE_URL", "DEMO_FIXTURES"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("API_BASE_URL", stub.url)
    at = AppTest.from_file(APP, default_timeout=30)
    at.query_params["mode"] = "replay"  # the Simulation Lab is the default page now
    at.run()
    moved = copy.deepcopy(data)
    moved["items"][0].update(x=4.0, y=5.0, observed_at="2026-12-05T12:00:20Z", sequence=9)
    stub.set("GET", "/api/v1/assets", 200, moved)
    at.run()
    rows = at.dataframe[0].value
    row = rows[rows["ID"] == "demo-01"].iloc[0]
    assert row["X (m)"] == "4.00" and row["Y (m)"] == "5.00" and row["Seq"] == "9"


def test_invalid_config_stops_with_message(monkeypatch):
    at = run_app(monkeypatch, DEMO_FIXTURES="perhaps")
    assert any("Configuration error" in e.value for e in at.error)
