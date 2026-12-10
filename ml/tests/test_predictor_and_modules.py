"""ML05, ML09-ML10, ML13-ML18, ML22-ML25 on SYNTHETIC fixtures (behaviour, not dataset performance)."""
import math

import numpy as np
import pytest

from bleloc.baselines import NearestAnchor, Trilateration
from bleloc.predictor import InvalidInputError
from bleloc.robustness import add_noise, drop_observed
from bleloc.smoothing import EMA, Kalman, MovingAverage, smooth_sequence

BACKEND_KEYS = {"x", "y", "room_id", "confidence", "confidence_kind"}


def test_ml13_ml14_ml25_output_matches_backend_schema(toy_predictor):
    out = toy_predictor.predict({"WAP1": -61, "WAP2": -81, "WAP3": None})
    assert set(out) == BACKEND_KEYS
    assert isinstance(out["room_id"], str) and out["room_id"] == "1"
    assert all(isinstance(out[k], float) and math.isfinite(out[k]) for k in ("x", "y"))
    assert out["confidence_kind"] in ("unavailable", "uncalibrated_score", "calibrated_probability")
    assert out["confidence"] is None or 0 <= out["confidence"] <= 1
    assert (out["confidence"] is None) == (out["confidence_kind"] == "unavailable")


def test_ml22_insertion_order_does_not_matter(toy_predictor):
    a = toy_predictor.predict({"WAP1": -61, "WAP2": -81, "WAP3": None})
    b = toy_predictor.predict({"WAP3": None, "WAP2": -81, "WAP1": -61})
    assert a == b


def test_missing_key_none_and_sentinel_are_equivalent(toy_predictor):
    a = toy_predictor.predict({"WAP1": -61, "WAP2": -81})
    b = toy_predictor.predict({"WAP1": -61, "WAP2": -81, "WAP3": None})
    c = toy_predictor.predict({"WAP1": -61, "WAP2": -81, "WAP3": -105})
    assert a == b == c


@pytest.mark.parametrize("bad", [{"WAP1": "x"}, {"WAP1": True}, {"WAP1": float("nan")}, {"WAP1": float("inf")},
                                 {"WAP1": 5.0}, {"WAP1": -200.0}, ["WAP1", -60]])
def test_ml05_invalid_input_rejected(toy_predictor, bad):
    with pytest.raises(InvalidInputError):
        toy_predictor.predict(bad)


def test_ml23_unknown_anchor_rejected(toy_predictor):
    with pytest.raises(InvalidInputError, match="unknown anchor"):
        toy_predictor.predict({"WAP1": -60, "WAP99": -70})


def test_ml24_all_missing_is_controlled_error(toy_predictor):
    with pytest.raises(InvalidInputError, match="no anchor observed"):
        toy_predictor.predict({"WAP1": None, "WAP2": -105})


def test_ml15_unavailable_confidence_when_model_has_no_probabilities(toy_predictor):
    class NoProba:
        classes_ = np.array(["1"])

        def predict(self, F):
            return np.array(["1"] * len(F))
    toy_predictor.room_model = NoProba()
    out = toy_predictor.predict({"WAP1": -60})
    assert out["confidence"] is None and out["confidence_kind"] == "unavailable"


def test_ml09_nearest_anchor_uses_strongest_anchor():
    axy = np.array([[0.0, 0.0], [10.0, 0.0]])
    R = np.array([[-50, -90], [-90, -50], [-55, np.nan]], float)
    na = NearestAnchor(axy).fit(R[:2], np.array(["A", "B"]))
    xy, rooms = na.predict(R)
    assert xy.tolist() == [[0, 0], [10, 0], [0, 0]] and rooms.tolist() == ["A", "B", "A"]


def test_ml10_trilateration_recovers_position_with_ideal_path_loss():
    axy = np.array([[0.0, 0.0], [10.0, 0.0], [0.0, 10.0], [10.0, 10.0]])
    rng = np.random.default_rng(0)
    pts = rng.uniform(1, 9, size=(200, 2))
    d = np.linalg.norm(pts[:, None] - axy[None], axis=-1)
    R = -40 - 10 * 2.0 * np.log10(d)  # synthetic: P0=-40 dBm, n=2
    tri = Trilateration(axy).fit(R, pts, np.array(["r"] * len(pts)))
    assert abs(tri.p0_ + 40) < 1e-6 and abs(tri.n_ - 2) < 1e-6
    est, _, under = tri.predict(R[:20])
    assert under == 0 and np.abs(est - pts[:20]).max() < 1e-3


def test_trilateration_underdetermined_falls_back_to_centroid():
    axy = np.array([[0.0, 0.0], [10.0, 0.0], [0.0, 10.0]])
    tri = Trilateration(axy).fit(np.array([[-50, -60, -60.0]]), np.array([[2.0, 2.0]]), np.array(["r"]))
    est, _, under = tri.predict(np.array([[-50, np.nan, np.nan]]))
    assert under == 1 and est.tolist() == [[0.0, 0.0]]


def test_ml16_drop_observed_keeps_one_anchor():
    R = np.array([[-60, -70, -80, np.nan], [-60, np.nan, np.nan, np.nan]], float)
    out = drop_observed(R, 2, seed=0)
    assert (~np.isnan(out[0])).sum() == 1 and (~np.isnan(out[1])).sum() == 1
    assert np.isnan(drop_observed(R, 0.5, seed=0)).sum() >= np.isnan(R).sum()


def test_ml17_noise_only_on_observed_and_clipped():
    R = np.array([[-60, np.nan], [-1, -126]], float)
    out = add_noise(R, 10, seed=1)
    assert np.isnan(out[0, 1]) and (out[~np.isnan(out)] <= 0).all() and (out[~np.isnan(out)] >= -127).all()
    assert np.array_equal(add_noise(R, 0, 1), R, equal_nan=True)


@pytest.mark.parametrize("filt", [MovingAverage(3), EMA(0.5), Kalman()])
def test_ml18_smoothing_constant_input_and_reset(filt):
    seq = np.tile([[3.0, 4.0]], (10, 1))
    assert np.allclose(smooth_sequence(filt, seq), seq)
    filt.update("a", [100.0, 100.0])
    filt.reset("a")
    assert np.allclose(filt.update("a", [1.0, 2.0]), [1.0, 2.0])  # no memory after reset
    filt.update("b", [5.0, 5.0])
    filt.reset()
    assert np.allclose(filt.update("b", [0.0, 0.0]), [0.0, 0.0])


def test_smoothing_state_is_per_asset():
    f = EMA(0.5)
    f.update("a", [0.0, 0.0])
    assert np.allclose(f.update("b", [10.0, 10.0]), [10.0, 10.0])
