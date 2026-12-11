"""Client-boundary tests: a fake session stands in for HTTP (F08, F09 plus contract validation)."""
import json
import os
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest  # noqa: E402

from api_client import ApiClient, FixtureClient  # noqa: E402
from config import ConfigError, load_config  # noqa: E402

ASSET = {"asset_id": "demo-01", "floor_id": "floor-1", "observed_at": "2026-12-05T12:00:00Z",
         "source_timestamp": None, "x": 2.0, "y": 3.0, "room_id": "R1", "confidence": None,
         "confidence_kind": "unavailable", "source": "dataset_replay", "model_mode": "mock",
         "rssi": {"A1": -65, "A2": None}, "sequence": 1}


class Resp:
    def __init__(self, status=200, body=None, text=None):
        self.status_code = status
        self.text = text if text is not None else json.dumps(body)


class FakeSession:
    def __init__(self, *outcomes):
        self.outcomes, self.calls = list(outcomes), []

    def request(self, method, url, params=None, timeout=None):
        self.calls.append((method, url, params, timeout))
        out = self.outcomes.pop(0) if len(self.outcomes) > 1 else self.outcomes[0]
        if isinstance(out, Exception):
            raise out
        return out


def client(*outcomes):
    s = FakeSession(*outcomes)
    return ApiClient("http://x", session=s), s


def test_success_assets():
    c, s = client(Resp(200, {"items": [ASSET], "replay_status": "running"}))
    r = c.assets()
    assert r.ok and r.data["items"][0]["asset_id"] == "demo-01"
    assert s.calls[0][3] == 3.0  # 3 s timeout


def test_empty_items_is_success():  # F08
    c, _ = client(Resp(200, {"items": [], "replay_status": "idle"}))
    r = c.assets()
    assert r.ok and r.data["items"] == []


def test_timeout_retries_get_once_then_fails():  # F09
    c, s = client(requests.exceptions.Timeout())
    r = c.assets()
    assert not r.ok and r.error_code == "timeout" and len(s.calls) == 2


def test_connection_refused():  # F09
    c, s = client(requests.exceptions.ConnectionError())
    r = c.health()
    assert not r.ok and r.error_code == "connection_error" and len(s.calls) == 2


def test_invalid_json_not_retried():  # F09
    c, s = client(Resp(200, text="<html>nope</html>"))
    r = c.assets()
    assert not r.ok and r.error_code == "invalid_json" and len(s.calls) == 1


def test_nan_rejected():
    c, _ = client(Resp(200, text='{"items": [], "replay_status": NaN}'))
    assert c.assets().error_code == "invalid_json"


def test_503_with_error_body_retried_once():  # F09
    body = {"error": {"code": "model_unavailable", "message": "model loading"}}
    c, s = client(Resp(503, body))
    r = c.assets()
    assert not r.ok and r.error_code == "model_unavailable" and r.error_message == "model loading"
    assert r.status_code == 503 and len(s.calls) == 2


def test_503_then_recovery():  # F09 recovery
    good = Resp(200, {"items": [], "replay_status": "idle"})
    c, s = client(Resp(503, {"error": {"code": "x", "message": "y"}}), good)
    assert c.assets().ok and len(s.calls) == 2


def test_404_and_422_default_codes():
    c, _ = client(Resp(404, text="not json"))
    assert c.history("nope").error_code == "not_found"
    c, _ = client(Resp(422, {"error": {"code": "bad_limit", "message": "limit must be > 0"}}))
    assert c.alerts(0).error_code == "bad_limit"


def test_post_never_retried():
    c, s = client(requests.exceptions.Timeout())
    r = c.replay_start()
    assert not r.ok and len(s.calls) == 1 and s.calls[0][0] == "POST"


def test_replay_routes():
    c, s = client(Resp(200, {"replay_status": "running"}))
    c.replay_start(); c.replay_stop(); c.replay_reset()
    assert [u for _, u, _, _ in s.calls] == ["http://x/api/v1/replay/start", "http://x/api/v1/replay/stop",
                                            "http://x/api/v1/replay/reset"]


def test_contract_violations_become_invalid_response():
    bad = dict(ASSET, confidence=1.5)
    c, _ = client(Resp(200, {"items": [bad], "replay_status": "running"}))
    assert c.assets().error_code == "invalid_response"
    bad = dict(ASSET, confidence=0.5, confidence_kind="unavailable")
    c, _ = client(Resp(200, {"items": [bad], "replay_status": "running"}))
    assert c.assets().error_code == "invalid_response"
    bad = dict(ASSET, confidence=None, confidence_kind="calibrated_probability")
    c, _ = client(Resp(200, {"items": [bad], "replay_status": "running"}))
    assert c.assets().error_code == "invalid_response"
    bad = dict(ASSET, source_timestamp="not-a-timestamp")
    c, _ = client(Resp(200, {"items": [bad], "replay_status": "running"}))
    assert c.assets().error_code == "invalid_response"
    bad = dict(ASSET, model_mode="real")
    c, _ = client(Resp(200, {"items": [bad], "replay_status": "running"}))
    assert c.assets().error_code == "invalid_response"
    bad = {k: v for k, v in ASSET.items() if k != "sequence"}
    c, _ = client(Resp(200, {"items": [bad], "replay_status": "running"}))
    assert "sequence" in c.assets().error_message
    bad_alert = {"alert_id": "a-1", "asset_id": "demo-01", "type": "zone_violation",
                 "observed_at": "not-a-ts", "message": "Entered R2", "sequence": 1}
    c, _ = client(Resp(200, {"items": [bad_alert]}))
    assert c.alerts().error_code == "invalid_response"
    bad_alert_seq = dict(bad_alert, observed_at="2026-12-05T12:00:00Z", sequence=True)
    c, _ = client(Resp(200, {"items": [bad_alert_seq]}))
    assert c.alerts().error_code == "invalid_response"


def test_history_url_and_limit():
    c, s = client(Resp(200, {"items": [ASSET]}))
    assert c.history("demo 01", 100).ok
    assert s.calls[0][1] == "http://x/api/v1/assets/demo%2001/history" and s.calls[0][2] == {"limit": 100}


def test_fixtures_valid_and_controls_disabled():
    f = FixtureClient()
    assert f.assets().ok and f.floor().ok and f.alerts().ok and f.history("demo-01").ok
    assert f.alerts(1).data["items"][0]["alert_id"] == "a-2"  # latest N, matching backend
    assert f.history("missing").error_code == "not_found"
    assert f.replay_start().error_code == "fixture_mode"
    asset = next(a for a in f.assets().data["items"] if a["asset_id"] == "demo-01")
    assert (asset["x"], asset["y"], asset["room_id"]) == (2.0, 3.0, "R1")


def test_config_validation():
    assert load_config({}).api_base_url == "http://127.0.0.1:8000"
    assert load_config({"DEMO_FIXTURES": "TRUE", "POLL_SECONDS": "2"}).demo_fixtures is True
    for bad in ({"DEMO_FIXTURES": "maybe"}, {"POLL_SECONDS": "abc"}, {"POLL_SECONDS": "0"},
                {"API_BASE_URL": "ftp://x"}):
        with pytest.raises(ConfigError):
            load_config(bad)


def test_unreachable_backend_fails_fast_within_one_refresh_then_retries():  # F09 / I16 responsiveness
    now = [100.0]
    s = FakeSession(requests.exceptions.ConnectionError(), requests.exceptions.ConnectionError(),
                    Resp(200, {"status": "ok", "model_mode": "mock", "dataset_ready": True}))
    c = ApiClient("http://x", session=s, clock=lambda: now[0])
    assert c.assets().error_code == "connection_error" and len(s.calls) == 2  # one GET retry
    r = c.alerts()  # same refresh pass: no further network wait
    assert r.error_code == "connection_error" and "not retried" in r.error_message and len(s.calls) == 2
    now[0] += 2.0  # next poll cycle
    assert c.health().ok and len(s.calls) == 3


def test_post_is_never_short_circuited():
    now = [0.0]
    s = FakeSession(requests.exceptions.ConnectionError(), requests.exceptions.ConnectionError(),
                    Resp(200, {"replay_status": "running"}))
    c = ApiClient("http://x", session=s, clock=lambda: now[0])
    c.health()
    assert c.replay_start().ok and len(s.calls) == 3  # user action always reaches the network, once
