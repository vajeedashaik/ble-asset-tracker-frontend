"""Model adapter. The backend NEVER trains a model and NEVER passes ground truth to a model.

Interface (agreed with the ML lead - see README "Model integration"):
    predict(rssi: dict[str, float | None]) -> Prediction(x, y, room_id, confidence, confidence_kind)

Trained bundle (joblib, TRUSTED LOCAL FILES ONLY - unpickling executes code) - PROPOSED layout:
    {"anchor_ids": [...], "preprocessing": <description or object>, "version": "...",
     "coordinate_frame": "...", "predictor": <object with .predict(dict) -> dict>}
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from .schemas import Floor

log = logging.getLogger("tracker.model")
VALID_KINDS = ("unavailable", "uncalibrated_score", "calibrated_probability")


class ModelUnavailableError(RuntimeError):
    """Model/bundle missing or failed to load -> HTTP 503 on replay start."""


class ModelPredictionError(RuntimeError):
    """Model raised or returned an invalid result -> replay status 'error'."""


@dataclass(frozen=True)
class Prediction:
    x: float
    y: float
    room_id: str | None
    confidence: float | None
    confidence_kind: str


def _num(v: Any, name: str) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)):
        raise ModelPredictionError(f"invalid prediction field: {name}")
    return float(v)


def validate_prediction(p: Any) -> Prediction:
    """Reject NaN/inf coordinates, bad confidence, inconsistent confidence_kind, bad room id."""
    get = (lambda k: p.get(k)) if isinstance(p, dict) else (lambda k: getattr(p, k, None))
    if p is None:
        raise ModelPredictionError("model returned nothing")
    x, y = _num(get("x"), "x"), _num(get("y"), "y")
    room = get("room_id")
    if room is not None and (not isinstance(room, str) or not room):
        raise ModelPredictionError("invalid prediction field: room_id")
    conf, kind = get("confidence"), get("confidence_kind") or "unavailable"
    if kind not in VALID_KINDS:
        raise ModelPredictionError("invalid prediction field: confidence_kind")
    if conf is None:
        if kind != "unavailable":
            raise ModelPredictionError("confidence_kind set but confidence is null")
    else:
        conf = _num(conf, "confidence")
        if not 0.0 <= conf <= 1.0 or kind == "unavailable":
            raise ModelPredictionError("invalid prediction field: confidence")
    return Prediction(x, y, room, conf, kind)


class ModelAdapter(Protocol):
    mode: str
    ready: bool
    version: str

    def predict(self, rssi: dict[str, float | None]) -> Prediction: ...


def _in_polygon(x: float, y: float, poly: list[list[float]]) -> bool:
    inside = False
    j = len(poly) - 1
    for i in range(len(poly)):
        xi, yi, xj, yj = poly[i][0], poly[i][1], poly[j][0], poly[j][1]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


class MockAdapter:
    """ILLUSTRATIVE ONLY. Deterministic pseudo-position derived from a hash of the RSSI input, inside the
    ILLUSTRATIVE fixture floor. Not ML inference. Confidence is always null."""
    mode = "mock"
    ready = True
    version = "mock-hash-v1"

    def __init__(self, mock_floor: Floor) -> None:
        self._floor = mock_floor

    def predict(self, rssi: dict[str, float | None]) -> Prediction:
        digest = hashlib.sha256(json.dumps(sorted(rssi.items()), sort_keys=True).encode()).hexdigest()
        b = self._floor.bounds
        fx, fy = int(digest[:8], 16) / 0xFFFFFFFF, int(digest[8:16], 16) / 0xFFFFFFFF
        x = round(b.xmin + fx * (b.xmax - b.xmin), 2)
        y = round(b.ymin + fy * (b.ymax - b.ymin), 2)
        room = next((r.room_id for r in self._floor.rooms if _in_polygon(x, y, r.polygon)), None)
        return Prediction(x, y, room, None, "unavailable")


class TrainedAdapter:
    mode = "trained"
    ready = True

    def __init__(self, bundle: dict[str, Any]) -> None:
        missing = [k for k in ("anchor_ids", "preprocessing", "version", "coordinate_frame", "predictor") if k not in bundle]
        if missing:
            raise ModelUnavailableError(f"model bundle missing keys: {missing}")
        if not callable(getattr(bundle["predictor"], "predict", None)):
            raise ModelUnavailableError("bundle['predictor'] has no predict()")
        self._anchors: list[str] = [str(a) for a in bundle["anchor_ids"]]
        if not self._anchors:
            raise ModelUnavailableError("bundle anchor_ids is empty")
        self._predictor = bundle["predictor"]
        self.version = str(bundle["version"])
        self.coordinate_frame = str(bundle["coordinate_frame"])

    @classmethod
    def from_path(cls, path: Path | None) -> "TrainedAdapter":
        if path is None or not Path(path).is_file():
            raise ModelUnavailableError("trained model bundle not found (set MODEL_PATH)")
        import joblib  # only needed in trained mode; TRUSTED local artifacts only
        log.warning("loading trusted local model bundle (pickle) from %s", Path(path).name)
        try:
            bundle = joblib.load(path)
        except Exception as exc:
            raise ModelUnavailableError(f"model bundle failed to load: {type(exc).__name__}") from exc
        if not isinstance(bundle, dict):
            raise ModelUnavailableError("model bundle must be a dict")
        return cls(bundle)

    def predict(self, rssi: dict[str, float | None]) -> Prediction:
        extra = set(rssi) - set(self._anchors)
        if extra:
            raise ModelPredictionError(f"record has anchors the model does not know: {sorted(extra)}")
        ordered = {a: rssi.get(a) for a in self._anchors}  # absent anchors -> None (unavailable)
        try:
            out = self._predictor.predict(ordered)
        except Exception as exc:
            raise ModelPredictionError(f"model raised {type(exc).__name__}") from exc
        return validate_prediction(out)


class UnavailableAdapter:
    """Placeholder when trained mode is configured but the bundle cannot be loaded. NEVER falls back to mock."""
    mode = "trained"
    ready = False
    version = "unavailable"

    def __init__(self, reason: str) -> None:
        self.reason = reason

    def predict(self, rssi):  # pragma: no cover - engine refuses to start before this is reachable
        raise ModelUnavailableError(self.reason)


def build_adapter(mode: str, model_path: Path | None, mock_floor: Floor) -> ModelAdapter:
    if mode == "mock":
        return MockAdapter(mock_floor)
    try:
        return TrainedAdapter.from_path(model_path)
    except ModelUnavailableError as exc:
        log.error("trained model unavailable: %s", exc)
        return UnavailableAdapter(str(exc))
