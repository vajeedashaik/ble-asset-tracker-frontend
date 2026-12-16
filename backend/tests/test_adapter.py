import math

import pytest

from app.model_adapter import (MockAdapter, ModelPredictionError, ModelUnavailableError, TrainedAdapter,
                               UnavailableAdapter, build_adapter, validate_prediction)
from app.main import _load_floor, MOCK_FLOOR_PATH
from tests.helpers import ScriptedAdapter, make_engine, make_records, run, wait_for
from app.schemas import ReplayStatus


def test_b04_adapter_receives_rssi_only_and_response_has_no_ground_truth():
    async def go():
        recs = make_records(3)
        spy = ScriptedAdapter()
        eng, store = make_engine(recs, spy)
        await eng.start()
        assert await wait_for(lambda: eng.status is ReplayStatus.completed)
        return spy, store
    spy, store = run(go())
    assert len(spy.calls) == 3
    for i, call in enumerate(spy.calls):
        assert call == {"A1": -60.0 - i, "A2": None}  # RSSI map only
    # The generated UTC timestamp can legitimately end in .999Z.
    blob = " ".join(a.model_dump_json(exclude={"observed_at"}) for a in store.history("demo-01", 10))
    assert "true_" not in blob and "TRUTH-LEAK" not in blob and "999" not in blob
    assert all(a.x != 999.0 and a.room_id != "TRUTH-LEAK" for a in store.history("demo-01", 10))


def test_mock_is_deterministic_inside_bounds_and_confidence_null():
    floor = _load_floor(MOCK_FLOOR_PATH)
    m = MockAdapter(floor)
    p1, p2 = m.predict({"A1": -60.0, "A2": None}), m.predict({"A1": -60.0, "A2": None})
    assert p1 == p2 and p1.confidence is None and p1.confidence_kind == "unavailable"
    for i in range(50):
        p = m.predict({"A1": -50.0 - i})
        assert 0 <= p.x <= 10 and 0 <= p.y <= 8
        assert p.room_id in ("R1", "R2")
    assert m.mode == "mock"


@pytest.mark.parametrize("bad", [
    {"x": math.nan, "y": 1.0}, {"x": 1.0, "y": math.inf}, {"x": "1", "y": 1.0}, {"x": True, "y": 1.0},
    {"x": 1.0, "y": 1.0, "confidence": 1.5, "confidence_kind": "uncalibrated_score"},
    {"x": 1.0, "y": 1.0, "confidence": 0.5},                       # kind missing -> unavailable
    {"x": 1.0, "y": 1.0, "confidence": None, "confidence_kind": "calibrated_probability"},
    {"x": 1.0, "y": 1.0, "confidence_kind": "magic"}, {"x": 1.0, "y": 1.0, "room_id": ""}, None,
])
def test_validate_prediction_rejects_invalid(bad):
    with pytest.raises(ModelPredictionError):
        validate_prediction(bad)


def test_validate_prediction_accepts_valid():
    p = validate_prediction({"x": 1, "y": 2.5, "room_id": "R1", "confidence": 0.7, "confidence_kind": "uncalibrated_score"})
    assert (p.x, p.y, p.room_id, p.confidence) == (1.0, 2.5, "R1", 0.7)


class _Pred:
    def predict(self, rssi):
        self.seen = rssi
        return {"x": 1.0, "y": 2.0, "room_id": "R1", "confidence": None, "confidence_kind": "unavailable"}


def _bundle(**over):
    b = {"anchor_ids": ["A1", "A2", "A3"], "preprocessing": "none", "version": "v-test",
         "coordinate_frame": "floor-local-m", "predictor": _Pred()}
    b.update(over)
    return b


def test_trained_adapter_orders_anchors_and_passes_rssi_only():
    b = _bundle()
    t = TrainedAdapter(b)
    p = t.predict({"A2": -70.0, "A1": -60.0})
    assert list(b["predictor"].seen) == ["A1", "A2", "A3"] and b["predictor"].seen["A3"] is None
    assert p.x == 1.0 and t.mode == "trained" and t.version == "v-test"


def test_trained_adapter_rejects_unknown_anchor_and_bad_bundle():
    with pytest.raises(ModelPredictionError):
        TrainedAdapter(_bundle()).predict({"ZZ": -60.0})
    with pytest.raises(ModelUnavailableError):
        TrainedAdapter({"anchor_ids": ["A1"]})
    with pytest.raises(ModelUnavailableError):
        TrainedAdapter(_bundle(predictor=object()))


def test_trained_adapter_missing_file_and_no_silent_mock(tmp_path):
    with pytest.raises(ModelUnavailableError):
        TrainedAdapter.from_path(tmp_path / "nope.joblib")
    ad = build_adapter("trained", tmp_path / "nope.joblib", _load_floor(MOCK_FLOOR_PATH))
    assert isinstance(ad, UnavailableAdapter) and ad.mode == "trained" and ad.ready is False
