"""Checks for the integration/UI enhancements: coordinate-only fallback, status badges, selected-asset card,
replay hints and sidebar state. Pure functions are tested directly; app behaviour with AppTest + stub server."""
import copy
import json
import sys
from pathlib import Path

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from formatting import badge, effective_model_modes, replay_hint, rssi_snapshot  # noqa: E402
from views.floor import COORDINATES_ONLY_NOTE, build_coordinates_figure, build_floor_figure  # noqa: E402
from views.selected import build_rssi_snapshot_figure  # noqa: E402
from views.replay_panel import perspective_view, style_chart  # noqa: E402

APP = str(ROOT / "app.py")
FIX = ROOT / "fixtures"


def load(name):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def A(aid, x, y, floor="floor-1", mode="trained", rssi=None):
    return {"asset_id": aid, "floor_id": floor, "x": x, "y": y, "room_id": None, "confidence": None,
            "confidence_kind": "unavailable", "model_mode": mode, "observed_at": "2026-12-05T12:00:00Z",
            "source_timestamp": None, "sequence": 1, "source": "dataset_replay",
            "rssi": rssi if rssi is not None else {"A1": -65, "A2": None}}


# ----------------------------------------------------------------------------- pure helpers
def test_badge_escapes_brackets():
    assert badge("running", "green") == ":green-background[running]"
    assert "[" not in badge("a[b]", "red")[len(":red-background["):-1]


def test_model_mode_falls_back_to_health_only_without_items():
    assert effective_model_modes({"model_mode": "mock"}, []) == ["mock"]
    assert effective_model_modes({"model_mode": "mock"}, [A("a", 1, 1, mode="trained")]) == ["trained"]
    assert effective_model_modes(None, []) == []


def test_replay_hints_explain_reset_requirement():
    assert "Reset" in replay_hint("completed") and "no automatic loop" in replay_hint("completed")
    assert "Reset" in replay_hint("error")
    assert replay_hint("running") is None and replay_hint(None) is None


def test_rssi_snapshot_keeps_null_separate_never_zero():
    readings, missing = rssi_snapshot({"rssi": {"A2": -70, "A1": None, "A3": -60.5}})
    assert readings == [("A2", -70.0), ("A3", -60.5)] and missing == ["A1"]
    assert rssi_snapshot(None) == ([], [])


def test_rssi_snapshot_figure_omits_null_anchors():
    fig = build_rssi_snapshot_figure({"rssi": {"A1": -65, "A2": None, "A3": -80}})
    assert list(fig.data[0].y) == ["A1", "A3"] and list(fig.data[0].x) == [-65.0, -80.0]
    assert build_rssi_snapshot_figure({"rssi": {"A1": None}}) is None


def test_coordinates_only_figure_invents_no_geometry():
    ff = build_coordinates_figure([A("demo-01", 120.0, -4.0), A("demo-02", None, None)], selected_id="demo-01")
    names = {t.name for t in ff.fig.data}
    assert "Anchor" not in names and "Room" not in names and "Restricted room" not in names
    assert ff.geometry_kind == "coordinates_only" and ff.fig.layout.title.text == COORDINATES_ONLY_NOTE
    assert ff.plotted == ["demo-01"] and ff.null_coord_ids == ["demo-02"]
    assert ff.out_of_bounds_ids == []  # no bounds known -> cannot judge, never clipped
    sel = [t for t in ff.fig.data if t.name == "Selected asset"][0]
    assert list(sel.x) == [120.0] and list(sel.y) == [-4.0]
    assert ff.fig.layout.yaxis.scaleanchor == "x"
    # Axes must frame plotted assets when floor bounds are absent (not stuck at [0, 1]).
    assert ff.fig.layout.xaxis.range[0] < 120.0 < ff.fig.layout.xaxis.range[1]
    assert ff.fig.layout.yaxis.range[0] < -4.0 < ff.fig.layout.yaxis.range[1]


def test_coordinates_only_path_frames_points_and_never_joins_floors():
    p1 = dict(A("demo-01", 10.0, 20.0, floor="floor-1"), sequence=1, observed_at="2026-12-05T12:00:00Z")
    p2 = dict(A("demo-01", 12.0, 22.0, floor="floor-1"), sequence=2, observed_at="2026-12-05T12:00:02Z")
    p3 = dict(A("demo-01", 50.0, 60.0, floor="floor-2"), sequence=3, observed_at="2026-12-05T12:00:04Z")
    ff = build_floor_figure({"floor_id": None, "geometry_source": None}, [p3], selected_id="demo-01",
                            path_items=[p1, p2, p3])
    path = [t for t in ff.fig.data if t.name == "History path (oldest to newest)"][0]
    assert list(path.x) == [10.0, 12.0, None, 50.0]
    assert ff.fig.layout.xaxis.range[0] < 10.0 and ff.fig.layout.xaxis.range[1] > 50.0
    pfig = perspective_view(style_chart(ff.fig), "test-rev")
    assert len(pfig.data) == len(ff.fig.data)


# ----------------------------------------------------------------------------- app behaviour
def run_app(monkeypatch, url):
    for k in ("API_BASE_URL", "DEMO_FIXTURES", "POLL_SECONDS"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("API_BASE_URL", url)
    at = AppTest.from_file(APP, default_timeout=30)
    at.query_params["mode"] = "replay"  # the Simulation Lab is the default page now
    at.run()
    return at


def texts(at):
    parts = [e.value for e in at.markdown] + [e.value for e in at.warning] + [e.value for e in at.error] \
        + [e.value for e in at.info] + [e.value for e in at.caption]
    return "\n".join(str(p) for p in parts)


def test_trained_floor_503_shows_coordinates_only(monkeypatch, stub):
    stub.set("GET", "/health", 200, {"status": "ok", "model_mode": "trained", "dataset_ready": True})
    stub.set("GET", "/api/v1/floor", 503, {"error": {"code": "floor_unavailable", "message": "no verified geometry"}})
    stub.set("GET", "/api/v1/assets", 200, {"items": [A("demo-01", 3.0, 4.0)], "replay_status": "running"})
    stub.set("GET", "/api/v1/alerts", 200, {"items": []})
    stub.set("GET", "/api/v1/assets/demo-01/history", 200, {"items": [A("demo-01", 3.0, 4.0)]})
    at = run_app(monkeypatch, stub.url)
    assert not at.exception
    t = texts(at)
    assert "floor_unavailable" in t and "Coordinates only" in t
    assert "map cannot be drawn" not in t and "ILLUSTRATIVE" not in t


def test_idle_backend_shows_health_model_mode_and_dataset(monkeypatch, stub):
    stub.set("GET", "/health", 200, {"status": "ok", "model_mode": "mock", "dataset_ready": True})
    stub.set("GET", "/api/v1/floor", 200, load("floor.json"))
    stub.set("GET", "/api/v1/assets", 200, {"items": [], "replay_status": "idle"})
    stub.set("GET", "/api/v1/alerts", 200, {"items": []})
    at = run_app(monkeypatch, stub.url)
    assert not at.exception
    t = texts(at)
    assert "mock (illustrative)" in t and "ready" in t and "Press Start" in t
    assert "not ML inference" in t  # mock backend labelled even before the first record


def test_start_disabled_after_completed_with_reset_hint(monkeypatch, stub):
    data = copy.deepcopy(load("assets.json"))
    data["replay_status"] = "completed"
    stub.set("GET", "/health", 200, {"status": "ok", "model_mode": "mock", "dataset_ready": True})
    stub.set("GET", "/api/v1/floor", 200, load("floor.json"))
    stub.set("GET", "/api/v1/assets", 200, data)
    stub.set("GET", "/api/v1/alerts", 200, {"items": []})
    for a in data["items"]:
        stub.set("GET", f"/api/v1/assets/{a['asset_id']}/history", 200, {"items": [a]})
    at = run_app(monkeypatch, stub.url)
    assert not at.exception
    start = [b for b in at.sidebar.button if "Start" in b.label][0]
    assert start.disabled
    assert any("Reset to replay again" in c.value for c in at.sidebar.caption)


def test_selected_asset_card_shows_latest_values(monkeypatch, stub):
    data = load("assets.json")
    stub.set("GET", "/health", 200, {"status": "ok", "model_mode": "mock", "dataset_ready": True})
    stub.set("GET", "/api/v1/floor", 200, load("floor.json"))
    stub.set("GET", "/api/v1/assets", 200, data)
    stub.set("GET", "/api/v1/alerts", 200, {"items": []})
    for a in data["items"]:
        stub.set("GET", f"/api/v1/assets/{a['asset_id']}/history", 200, {"items": [a]})
    at = run_app(monkeypatch, stub.url)
    assert not at.exception
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["X (m)"] == "2.00" and metrics["Y (m)"] == "3.00" and metrics["Room"] == "Room 1"
    t = texts(at)
    assert "No reading (null, not zero) from: A2" in t
    assert "No reading (null, not zero): A2" in t
    assert "strongest reported readings" not in t


def test_frame_inspector_clamps_stale_slider_after_history_shrink(monkeypatch, stub):
    hist = [dict(A("demo-01", float(i), float(i), mode="mock"), sequence=i,
                 observed_at=f"2026-12-05T12:00:0{i}Z") for i in range(1, 6)]
    stub.set("GET", "/health", 200, {"status": "ok", "model_mode": "mock", "dataset_ready": True})
    stub.set("GET", "/api/v1/floor", 200, load("floor.json"))
    stub.set("GET", "/api/v1/assets", 200, {"items": [hist[-1]], "replay_status": "running"})
    stub.set("GET", "/api/v1/alerts", 200, {"items": []})
    stub.set("GET", "/api/v1/assets/demo-01/history", 200, {"items": hist})
    for k in ("API_BASE_URL", "DEMO_FIXTURES", "POLL_SECONDS"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("API_BASE_URL", stub.url)
    at = AppTest.from_file(APP, default_timeout=30)
    at.query_params["mode"] = "replay"  # the Simulation Lab is the default page now
    at.run()
    assert not at.exception
    # Enable frame inspection at frame 5 of 5
    at.toggle(key="inspect_frames").set_value(True).run()
    assert not at.exception
    assert at.session_state["frame:demo-01"] == 5
    # History shrinks (e.g. after backend reset + restart) while inspect_frames is still active
    stub.set("GET", "/api/v1/assets", 200, {"items": [hist[1]], "replay_status": "running"})
    stub.set("GET", "/api/v1/assets/demo-01/history", 200, {"items": hist[:2]})
    at.run()
    assert not at.exception
    assert at.session_state["frame:demo-01"] == 2
